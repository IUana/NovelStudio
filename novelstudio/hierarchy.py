"""Series → Book → Volume → Chapter 统一层级（P2：结构与迁移，尚不影响读取行为）。

一个 db = 一个 Series。单本 / 上下册 / 多部连载用同一套结构：
  单本 = 1 个 Book + 1 个 Volume；上下册 = 1 个 Book + 2 个 Volume；多部 = 多个 Book。
`chapters.ch` 仍是系列内全局唯一的整数（状态机、版本表不动），volume_id / disp_no 只是归属与显示序号。

两种顺序（P5，D36）：
- 写作顺序 = `ch`：主键、状态机游标、版本表都用它。
- 故事顺序 = `seq = 所属部的 timeline_order * SEQ_UNIT + ch`：重放、事实区间比较、「最近几章」都用它。
  部内叙事顺序 = 故事顺序（不支持部内倒叙），所以部内直接沿用 ch；跨部由 timeline_order 决定先后。
  后写的前传章号更大，但 seq 更小——按 ch 重放会让前传的状态覆盖后传，这正是要用 seq 的原因。
seq 不落库，每次现算（见 story_seq）：时间轴一动，旧值就错，现算没有过期问题；但事实的「谁关闭谁」依赖顺序，
所以 move_book / assign_chapters 之后必须 replay。

为什么默认值写死 'b1' / 'b1v1'：旧代码插入 chapters / facts 等行时不认识新列，
靠列的 DEFAULT 自动归到默认部卷，P2 因此不用改任何业务写入路径。
"""
DEFAULT_BOOK = "b1"
DEFAULT_VOLUME = "b1v1"
MODES = ("sequential", "episodic")
STORY_TIME_UNIT = 1_000_000   # story_time = timeline_order * UNIT + story_day，story_day 须小于它
SEQ_UNIT = 1_000_000          # seq = timeline_order * UNIT + ch，ch 须小于它

TABLES = """
CREATE TABLE IF NOT EXISTS books(
  id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', seq INTEGER NOT NULL,
  continuity_mode TEXT NOT NULL DEFAULT 'sequential',
  timeline_order INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'active');
CREATE TABLE IF NOT EXISTS volumes(
  id TEXT PRIMARY KEY, book_id TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', seq INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'active');
CREATE TABLE IF NOT EXISTS book_cast(book_id TEXT NOT NULL, entity_id TEXT NOT NULL, PRIMARY KEY(book_id, entity_id));
CREATE TABLE IF NOT EXISTS snapshots(
  id INTEGER PRIMARY KEY, level TEXT NOT NULL, ref_id TEXT NOT NULL, body TEXT NOT NULL,
  src_hash TEXT, created_at REAL, stale INTEGER NOT NULL DEFAULT 0);
"""

# (表, 列, DDL)。ALTER ADD COLUMN 只允许常量默认值。
COLUMNS = (
    ("chapters", "volume_id", f"TEXT NOT NULL DEFAULT '{DEFAULT_VOLUME}'"),
    ("chapters", "disp_no", "INTEGER"),
    ("chapters", "story_time", "REAL"),
    # P2 沿用旧行为：已有实体视为系列共享(core)。新实体的 scope 由 P4 的抽取逻辑显式写 'book'。
    ("entities", "scope", "TEXT NOT NULL DEFAULT 'core'"),
    ("entities", "owner_id", "TEXT"),
    ("world_rules", "scope", "TEXT NOT NULL DEFAULT 'core'"),
    ("threads", "book_id", f"TEXT NOT NULL DEFAULT '{DEFAULT_BOOK}'"),
    ("deltas", "book_id", f"TEXT NOT NULL DEFAULT '{DEFAULT_BOOK}'"),
    ("facts", "book_id", f"TEXT NOT NULL DEFAULT '{DEFAULT_BOOK}'"),
    ("notes", "book_id", f"TEXT NOT NULL DEFAULT '{DEFAULT_BOOK}'"),
    # P7（D42）：每部 / 每卷的计划章节范围。NULL = 不限（单部项目的 b1 用全书章数 n）
    ("books", "first_ch", "INTEGER"),
    ("books", "last_ch", "INTEGER"),
    ("volumes", "first_ch", "INTEGER"),
    ("volumes", "last_ch", "INTEGER"),
    # P7（D41）：线索的作用域与计划收束的部；status: open / closed（作者在部末判定收掉）
    ("threads", "scope", "TEXT NOT NULL DEFAULT 'book'"),
    ("threads", "planned_payoff_book", "TEXT"),
    ("threads", "status", "TEXT NOT NULL DEFAULT 'open'"),
)


def migrate(db) -> None:
    """幂等：建表、补列、建默认部卷、回填显示序号与 story_time。旧项目迁移后行为不变。"""
    db.conn.executescript(TABLES)
    for table, col, ddl in COLUMNS:
        if col not in {r["name"] for r in db.q(f"PRAGMA table_info({table})")}:
            db.x(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
    with db.tx():
        if not db.one("SELECT 1 FROM books LIMIT 1"):
            db.x("INSERT INTO books(id, title, seq, timeline_order) VALUES (?, '', 1, 1)", DEFAULT_BOOK)
        if not db.one("SELECT 1 FROM volumes LIMIT 1"):
            db.x("INSERT INTO volumes(id, book_id, title, seq) VALUES (?, ?, '', 1)", DEFAULT_VOLUME, DEFAULT_BOOK)
        db.x("UPDATE chapters SET disp_no = ch WHERE disp_no IS NULL")
        recompute_story_time(db)


def recompute_story_time(db) -> None:
    """story_time 是纯派生值：任何时间轴变动后重算即可，没有迁移风险。"""
    db.x("UPDATE chapters SET story_time = CASE WHEN story_day IS NULL THEN NULL ELSE "
         "(SELECT b.timeline_order FROM books b JOIN volumes v ON v.book_id = b.id "
         f"WHERE v.id = chapters.volume_id) * {STORY_TIME_UNIT} + story_day END")


def volume_for_ch(db, ch: int) -> str:
    """第 ch 章属于哪一卷：已有章节行按行；还没写的章按粗纲里规划的卷范围（D42）；都没有就落在当前活动卷。"""
    row = db.one("SELECT volume_id FROM chapters WHERE ch = ?", ch)
    if row:
        return row["volume_id"]
    row = db.one("SELECT id FROM volumes WHERE first_ch IS NOT NULL AND first_ch <= ? AND last_ch >= ? "
                 "ORDER BY seq LIMIT 1", ch, ch)
    if row:
        return row["id"]
    row = db.one("SELECT v.id FROM books b JOIN volumes v ON v.book_id = b.id WHERE b.first_ch IS NOT NULL "
                 "AND b.first_ch <= ? AND (b.last_ch IS NULL OR b.last_ch >= ?) ORDER BY v.seq DESC LIMIT 1", ch, ch)
    return row["id"] if row else active_volume(db)


def book_for_ch(db, ch: int) -> str:
    return db.one("SELECT book_id FROM volumes WHERE id = ?", volume_for_ch(db, ch))["book_id"]


def story_seq(db):
    """返回 ch -> seq 的函数（故事顺序）。ch ≤ 0（设定集、全局裁定）的 seq 就是 ch 本身，排在一切章节之前。
    还没有章节行的 ch（正在写的章、给未来章节的手动裁定）按「当前活动卷」所属的部计算，与 view_for 的约定一致。"""
    tl = {r["id"]: r["timeline_order"] for r in db.q("SELECT id, timeline_order FROM books")}
    book_of = {r["ch"]: r["book_id"] for r in
               db.q("SELECT c.ch, v.book_id FROM chapters c JOIN volumes v ON v.id = c.volume_id")}
    planned = [(r["first_ch"], r["last_ch"], r["book_id"]) for r in
               db.q("SELECT first_ch, last_ch, id AS book_id FROM books WHERE first_ch IS NOT NULL")]
    row = db.one("SELECT book_id FROM volumes WHERE id = ?", active_volume(db))
    default = row["book_id"] if row else DEFAULT_BOOK

    def book(ch):
        if ch in book_of:
            return book_of[ch]
        for a, b, bid in planned:   # 还没写的章按规划的部范围归属，与 volume_for_ch 一致
            if a <= ch and (b is None or ch <= b):
                return bid
        return default

    def seq(ch):
        if ch is None:
            return None
        if ch <= 0:
            return ch
        return tl.get(book(ch), 1) * SEQ_UNIT + ch
    return seq


def _replay(db) -> None:
    """时间轴或章节归属变了：事实的先后（哪条关闭哪条）跟着变，必须重放。延迟导入，避免 canon ↔ hierarchy 循环。"""
    from .canon import Canon
    Canon(db).replay()


def _slug(db, table: str, prefix: str) -> str:
    n = db.one(f"SELECT COUNT(*) AS n FROM {table}")["n"] + 1
    while db.one(f"SELECT 1 FROM {table} WHERE id = ?", f"{prefix}{n}"):
        n += 1
    return f"{prefix}{n}"


def _timeline(db) -> list[str]:
    return [r["id"] for r in db.q("SELECT id FROM books ORDER BY timeline_order, seq")]


def _set_timeline(db, order: list[str]) -> None:
    """时间轴始终保持 1..n 的稠密整数名次：相对插入不会因反复取中点而精度耗尽。"""
    for rank, bid in enumerate(order, 1):
        db.x("UPDATE books SET timeline_order = ? WHERE id = ?", rank, bid)
    recompute_story_time(db)


def _place(order: list[str], bid: str, before: str | None, after: str | None) -> list[str]:
    if before and after:
        raise ValueError("before 与 after 只能指定一个")
    order = [b for b in order if b != bid]
    anchor = before or after
    if anchor is None:
        return order + [bid]
    if anchor not in order:
        raise KeyError(f"未知的部：{anchor}")
    i = order.index(anchor)
    order.insert(i if before else i + 1, bid)
    return order


def add_book(db, title: str = "", *, continuity_mode: str = "sequential",
             before: str | None = None, after: str | None = None) -> str:
    """新增一部。写作顺序 seq 永远追加在最后；故事时间轴位置由 before / after 相对指定（默认放最后）。"""
    if continuity_mode not in MODES:
        raise ValueError(f"continuity_mode 必须是 {MODES}")
    with db.tx():
        bid = _slug(db, "books", "b")
        seq = db.one("SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM books")["n"]
        order = _place(_timeline(db), bid, before, after)    # 先校验锚点，再落库
        db.x("INSERT INTO books(id, title, seq, continuity_mode, timeline_order) VALUES (?,?,?,?,0)",
             bid, title, seq, continuity_mode)
        _set_timeline(db, order)
        db.x("INSERT INTO volumes(id, book_id, title, seq) VALUES (?,?,'',1)", f"{bid}v1", bid)
    return bid


def move_book(db, book_id: str, *, before: str | None = None, after: str | None = None) -> None:
    """调整某部在故事时间轴上的位置（如给《龙族Ⅲ》补一部前传）。不改写作顺序，也不改任何章节。"""
    if not db.one("SELECT 1 FROM books WHERE id = ?", book_id):
        raise KeyError(f"未知的部：{book_id}")
    if book_id in (before, after):
        raise ValueError("不能相对自己定位")
    with db.tx():
        _set_timeline(db, _place(_timeline(db), book_id, before, after))
        _replay(db)


def set_continuity(db, book_id: str, mode: str) -> None:
    if mode not in MODES:
        raise ValueError(f"continuity_mode 必须是 {MODES}")
    if not db.one("SELECT 1 FROM books WHERE id = ?", book_id):
        raise KeyError(f"未知的部：{book_id}")
    db.x("UPDATE books SET continuity_mode = ? WHERE id = ?", mode, book_id)


def add_volume(db, book_id: str, title: str = "") -> str:
    if not db.one("SELECT 1 FROM books WHERE id = ?", book_id):
        raise KeyError(f"未知的部：{book_id}")
    with db.tx():
        seq = db.one("SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM volumes WHERE book_id = ?", book_id)["n"]
        vid = f"{book_id}v{seq}"
        db.x("INSERT INTO volumes(id, book_id, title, seq) VALUES (?,?,?,?)", vid, book_id, title, seq)
    return vid


def assign_chapters(db, volume_id: str, chs: list[int]) -> None:
    """把章节归入某卷（拆上下册 / 把已写章节划进新部）。同步冗余的 book_id 列、显示序号与 story_time。"""
    vol = db.one("SELECT book_id FROM volumes WHERE id = ?", volume_id)
    if not vol:
        raise KeyError(f"未知的卷：{volume_id}")
    with db.tx():
        base = db.one("SELECT COALESCE(MAX(disp_no), 0) AS n FROM chapters WHERE volume_id = ? AND ch NOT IN (%s)"
                      % ",".join("?" * len(chs)), volume_id, *chs)["n"] if chs else 0
        for i, ch in enumerate(sorted(chs), 1):
            db.x("UPDATE chapters SET volume_id = ?, disp_no = ? WHERE ch = ?", volume_id, base + i, ch)
            for table in ("deltas", "facts", "notes"):
                db.x(f"UPDATE {table} SET book_id = ? WHERE {'from_ch' if table == 'facts' else 'ch'} = ?",
                     vol["book_id"], ch)
        recompute_story_time(db)
        _replay(db)


def book_of_chapter(db, ch: int) -> str:
    row = db.one("SELECT v.book_id FROM chapters c JOIN volumes v ON v.id = c.volume_id WHERE c.ch = ?", ch)
    return row["book_id"] if row else DEFAULT_BOOK


def active_volume(db) -> str:
    """新章节默认落入的卷：kv 里显式指定的，否则取最后一部的最后一卷。"""
    vid = db.get("active_volume")
    if vid and db.one("SELECT 1 FROM volumes WHERE id = ?", vid):
        return vid
    row = db.one("SELECT v.id FROM volumes v JOIN books b ON b.id = v.book_id ORDER BY b.seq DESC, v.seq DESC LIMIT 1")
    return row["id"] if row else DEFAULT_VOLUME


def set_active_volume(db, volume_id: str) -> None:
    if not db.one("SELECT 1 FROM volumes WHERE id = ?", volume_id):
        raise KeyError(f"未知的卷：{volume_id}")
    db.put("active_volume", volume_id)


def register_chapter(db, ch: int) -> None:
    """新章节行落入规划的卷（没有规划就是当前活动卷）并分配显示序号；已存在的章节不动。"""
    if db.one("SELECT 1 FROM chapters WHERE ch = ?", ch):
        return
    vid = volume_for_ch(db, ch)
    disp = db.one("SELECT COALESCE(MAX(disp_no), 0) + 1 AS n FROM chapters WHERE volume_id = ?", vid)["n"]
    db.x("INSERT INTO chapters(ch, volume_id, disp_no) VALUES (?,?,?)", ch, vid, disp)


def active_book(db) -> str:
    return db.one("SELECT book_id FROM volumes WHERE id = ?", active_volume(db))["book_id"]


def book(db, book_id: str):
    return db.one("SELECT * FROM books WHERE id = ?", book_id)


def set_book_range(db, book_id: str, first_ch: int, last_ch: int) -> None:
    db.x("UPDATE books SET first_ch = ?, last_ch = ? WHERE id = ?", first_ch, last_ch, book_id)


def plan_volumes(db, book_id: str, volumes: list[dict]) -> list[str]:
    """按粗纲里分好的卷（D42）建卷并写入章节范围：[{title, from_ch, to_ch}]，按顺序对应第 1、2… 卷。
    已有的卷只改标题和范围，不删（已经写进去的章节不能没有卷）。"""
    out = []
    with db.tx():
        for i, v in enumerate(volumes, 1):
            vid = f"{book_id}v{i}"
            if db.one("SELECT 1 FROM volumes WHERE id = ?", vid):
                db.x("UPDATE volumes SET title = ?, first_ch = ?, last_ch = ? WHERE id = ?",
                     v.get("title", ""), v["from_ch"], v["to_ch"], vid)
            else:
                db.x("INSERT INTO volumes(id, book_id, title, seq, first_ch, last_ch) VALUES (?,?,?,?,?,?)",
                     vid, book_id, v.get("title", ""), i, v["from_ch"], v["to_ch"])
            out.append(vid)
    return out


def add_cast(db, book_id: str, entity_ids) -> None:
    """配角回归要显式引入（D37）：引入后该实体在本部可见，带着它在时间线上最近一次出场时的状态。"""
    if not book(db, book_id):
        raise KeyError(f"未知的部：{book_id}")
    for eid in entity_ids:
        if not db.one("SELECT 1 FROM entities WHERE id = ?", eid):
            raise KeyError(f"未知的实体：{eid}")
        db.x("INSERT OR IGNORE INTO book_cast(book_id, entity_id) VALUES (?, ?)", book_id, eid)


def cast_of(db, book_id: str) -> frozenset:
    return frozenset(r["entity_id"] for r in db.q("SELECT entity_id FROM book_cast WHERE book_id = ?", book_id))
