"""世界视图（View）：写 / 检查第 N 章时「能看到什么」的唯一定义。

可见性规则只在这里实现一次，Canon 的所有读取方法按 View 过滤，业务代码拿 `studio.canon_for(ch)` 即可，
不要自己拼 SQL 去读 facts / entities / notes / threads（tests/test_scope.py 有护栏测试守着）。

规则：
1. 实体：scope=core 总是可见；scope=book 仅所属部可见，或被本部粗纲的 cast_import 显式引入（D37）；
   scope=volume 仅所属卷可见。
2. 内容「已发生」(past，用于摘要、备注、线索事件、上一章)：
   - 本部：章号 ≤ 游标（游标 = 「第 ch-1 章结束时」）；
   - 他部：仅当 continuity_mode=sequential 且该部在故事时间轴上早于本部时整部可见——
     所以前传天然看不到后传，episodic 的部看不到任何别的部的摘要、备注和线索；
   - ch ≤ 0（设定集写入）总是已发生。
3. 槽位事实「已发生」(fact_past)：他部只要在时间轴上更早就算，不分 sequential / episodic（D39）。
   能看到哪些实体的事实已经由规则 1 管住：别部的配角不可见，core 和引入的配角带着最近状态延续。
   所以 sequential 与 episodic 的唯一区别，就是非槽位内容跨不跨部继承。
4. 事实可见 ⇔ 实体可见 ∧ 起点已发生 ∧ 终点未发生（未结束或结束于「未来」）。
5. 线索（D41）：本部的线索可见；别部的只有 scope=series 且那部在时间轴上更早时可见。
   book 级线索在部末必须收掉或升级成 series，所以别部的 book 级线索对后面的部没有意义。
单部项目里所有章节都在本部，规则退化为旧的 `from_ch <= ch AND (to_ch IS NULL OR to_ch > ch)`，行为不变。
"""
from dataclasses import dataclass, field

from . import hierarchy as h


@dataclass(frozen=True)
class View:
    book_id: str
    volume_id: str
    mode: str = "sequential"
    allowed_books: frozenset = frozenset()          # 可读的「他部」内容（sequential 且更早）
    earlier: frozenset = frozenset()                # 时间轴上更早的部（事实延续用）
    cast: frozenset = frozenset()                   # 本部引入的别部配角（D37）
    book_of: dict = field(default_factory=dict, hash=False, compare=False)   # ch -> book_id
    timeline: dict = field(default_factory=dict, hash=False, compare=False)  # book_id -> timeline_order

    def entity_ok(self, e) -> bool:
        scope = e["scope"]
        if scope == "core":
            return True
        if scope == "book":
            return e["owner_id"] == self.book_id or e["id"] in self.cast
        if scope == "volume":
            return e["owner_id"] == self.volume_id
        return False

    def past(self, ch, cursor: int) -> bool:
        if ch is None:
            return False
        if ch <= 0:
            return True
        b = self.book_of.get(ch, self.book_id)
        return ch <= cursor if b == self.book_id else b in self.allowed_books

    def fact_past(self, ch, cursor: int) -> bool:
        if ch is None:
            return False
        if ch <= 0:
            return True
        b = self.book_of.get(ch, self.book_id)
        return ch <= cursor if b == self.book_id else b in self.earlier

    def thread_ok(self, t) -> bool:
        if t["book_id"] == self.book_id:
            return True
        return t["scope"] == "series" and t["book_id"] in self.earlier

    def seq(self, ch):
        """故事顺序（D36）。还没有章节行的 ch 算作本部——正在写的章节就在本部。"""
        if ch is None or ch <= 0:
            return ch
        return self.timeline.get(self.book_of.get(ch, self.book_id), 0) * h.SEQ_UNIT + ch

    def book_ok(self, book_id) -> bool:
        return book_id == self.book_id or book_id in self.allowed_books


def view_for(db, ch: int) -> View:
    """写第 ch 章时的视图。章节行还不存在时，章节落在「当前活动卷」（见 hierarchy.active_volume）。"""
    vol = h.volume_for_ch(db, ch)   # 还没写的章按粗纲规划的卷，没有规划就是当前活动卷
    book = db.one("SELECT book_id FROM volumes WHERE id = ?", vol)["book_id"]
    b = db.one("SELECT continuity_mode, timeline_order FROM books WHERE id = ?", book)
    earlier = frozenset(r["id"] for r in db.q("SELECT id FROM books WHERE timeline_order < ?", b["timeline_order"]))
    allowed = earlier if b["continuity_mode"] == "sequential" else frozenset()
    book_of = {r["ch"]: r["book_id"] for r in
               db.q("SELECT c.ch, v.book_id FROM chapters c JOIN volumes v ON v.id = c.volume_id")}
    timeline = {r["id"]: r["timeline_order"] for r in db.q("SELECT id, timeline_order FROM books")}
    return View(book, vol, b["continuity_mode"], allowed_books=allowed, earlier=earlier, cast=h.cast_of(db, book),
                book_of=book_of, timeline=timeline)
