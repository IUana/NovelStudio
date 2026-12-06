"""Continuity Manager 的存储层：实体注册表 + 章节增量（deltas）+ 由增量重放出的时态事实表（facts）。

核心约定：
- deltas 是唯一的事实来源，facts 随时可以删掉重建（DESIGN 不变量 4）。
- fact 的 id 就是产生它的那条 set 增量的 id。replay 之后 id 不变，issue 里引用的 fact_id 才不会失效。
- 有效区间是半开的 [from_ch, to_ch)：第 3 章 set、第 7 章 end，表示第 3–6 章末这个状态都成立。
  state_after(ch) 返回「第 ch 章结束时」成立的事实，写第 ch+1 章、检测第 ch+1 章都用它。
- 区间里存的是章号，但「先后」一律按故事顺序 seq 比较（D36，见 hierarchy 模块说明）。
  后写的前传章号更大、seq 更小；按章号重放，前传的状态会覆盖后传。
"""
import json
import re

from . import hierarchy as h
from .db import DB

# 槽位 → 是否需要 key。需要 key 的槽位，同一实体可以同时有多条事实（左手、右手各一处伤）
SLOTS = {"境界": False, "位置": False, "生死": False, "目标": False,
         "伤势": True, "持有物": True, "关系": True, "已知信息": True}
KINDS = ("character", "location", "item", "technique", "faction")
ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
SOURCE_RANK = {"bible": 0, "extract": 1}   # 同一章内：设定集 → 抽取 → 裁决 / 手动（后者覆盖前者）
DEAD = ("死亡", "已死", "身亡")
MONOTONE = ("境界", "生死")   # 前传终点约束只看单调槽位（D38）；已知信息这类会反复变的不进约束


class Canon:
    """view=None：不过滤（作者视角 / 管理接口 / 旧行为）。view 不为空时所有读取按 scope.View 过滤；
    写第 ch 章相关的读取请用 `studio.canon_for(ch)`，不要直接用 `studio.canon`。"""

    def __init__(self, db: DB, view=None):
        self.db = db
        self.view = view

    def scoped(self, view) -> "Canon":
        return Canon(self.db, view)

    def _ent_ok(self, e) -> bool:
        return self.view is None or self.view.entity_ok(e)

    def seq_fn(self):
        """ch -> 故事顺序 seq。有视图时用视图的（未建章节行的 ch 算本部），无视图时按全局时间轴现算。
        要在循环里比较很多章时，先取一次函数再用，别每次调用都重算。"""
        return self.view.seq if self.view is not None else h.story_seq(self.db)

    def past_ch(self, ch, cursor: int) -> bool:
        """第 ch 章对当前视图是否「已发生」。无视图时按故事顺序比较：seq(ch) <= seq(cursor)。"""
        if self.view is not None:
            return self.view.past(ch, cursor)
        seq = self.seq_fn()
        return seq(ch) <= seq(cursor)

    def prev_ch(self, ch) -> int | None:
        """故事顺序上紧挨在第 ch 章之前、且对当前视图已发生的章节（「上一章结尾」用）。
        不能直接用 ch - 1：前传写在后面时，第一部续写的第 81 章的 ch - 1 是前传最后一章。"""
        seq = self.seq_fn()
        rows = self.db.q("SELECT ch FROM chapters WHERE current IS NOT NULL AND ch > 0 AND ch != ?", ch)
        cands = [r["ch"] for r in rows if self.past_ch(r["ch"], ch - 1) and seq(r["ch"]) < seq(ch)]
        return max(cands, key=seq) if cands else None

    # ---------- 实体 ----------
    def add_entity(self, id_, kind, name, aliases=(), *, tier="main", first_ch=0, status="active",
                   scope="core", owner_id=None):
        self.db.x("INSERT INTO entities(id, kind, name, aliases, tier, first_ch, status, scope, owner_id) "
                  "VALUES (?,?,?,?,?,?,?,?,?)",
                  id_, kind, name, json.dumps(list(aliases), ensure_ascii=False), tier, first_ch, status, scope, owner_id)

    def entity_any(self, id_):
        """不看视图：只用于 id 冲突检测与管理。校验「实体是否存在」请用 entity()。"""
        return self.db.one("SELECT * FROM entities WHERE id = ?", id_)

    def entity(self, id_):
        e = self.entity_any(id_)
        return e if e is not None and self._ent_ok(e) else None

    def names(self, id_) -> list[str]:
        e = self.entity(id_)
        return [e["name"], *json.loads(e["aliases"])] if e else []

    def add_alias(self, id_, alias):
        names = self.names(id_)
        if alias not in names:
            self.db.x("UPDATE entities SET aliases = ? WHERE id = ?",
                      json.dumps(names[1:] + [alias], ensure_ascii=False), id_)

    def resolve(self, name: str) -> str | None:
        """名字或别名 → id。Router 填槽、抽取校验都走这里；id 本身也认。"""
        name = (name or "").strip()
        for e in self.db.q("SELECT id, name, aliases, scope, owner_id FROM entities"):
            if not self._ent_ok(e):
                continue
            if name == e["id"] or name == e["name"] or name in json.loads(e["aliases"]):
                return e["id"]
        return None

    def mentioned(self, text: str, kind: str | None = None) -> list[str]:
        """正文里出现了哪些实体（按名字和别名做字符串匹配）。召回登场实体的生效事实时用。"""
        out = []
        for e in self.db.q("SELECT id, kind, name, aliases, scope, owner_id FROM entities"):
            if (kind and e["kind"] != kind) or not self._ent_ok(e):
                continue
            if any(n and n in text for n in [e["name"], *json.loads(e["aliases"])]):
                out.append(e["id"])
        return out

    def entities(self) -> list:
        """当前视图下可见的实体（按 kind, id 排序）。给模型列实体表用，不要自己 SELECT entities。"""
        return [e for e in self.db.q("SELECT * FROM entities ORDER BY kind, id") if self._ent_ok(e)]

    def threads(self) -> list:
        return [t for t in self.db.q("SELECT * FROM threads ORDER BY id")
                if self.view is None or self.view.thread_ok(t)]

    def final_summaries(self, before_ch: int, limit: int) -> list:
        """第 before_ch 章之前、对当前视图已发生的已定稿章节摘要，最近的在前。"""
        seq = self.seq_fn()
        rows = [r for r in self.db.q("SELECT ch, summary FROM chapters WHERE final = 1 AND ch != ?", before_ch)
                if self.past_ch(r["ch"], before_ch - 1)]
        return sorted(rows, key=lambda r: seq(r["ch"]), reverse=True)[:limit]

    def arcs_before(self, ch: int) -> list:
        """本卷之内的十章卷宗摘要（D40：更早的卷和部用 snapshots 里的卷 / 部摘要，不再用跨卷的十章块）。"""
        seq = self.seq_fn()
        vol = h.volume_for_ch(self.db, ch)
        rows = [r for r in self.db.q("SELECT a.start_ch, a.end_ch, a.summary FROM arcs a "
                                     "JOIN chapters c ON c.ch = a.start_ch WHERE c.volume_id = ?", vol)
                if r["end_ch"] != ch and self.past_ch(r["start_ch"], ch - 1) and self.past_ch(r["end_ch"], ch - 1)]
        return sorted(rows, key=lambda r: seq(r["start_ch"]))

    def label(self, id_) -> str:
        e = self.entity(id_)
        return e["name"] if e else id_

    PLACEHOLDER = {"character": "某人", "location": "某地"}

    def scrub(self, text: str) -> str:
        """把视图外实体的名字和别名换成「某人 / 某地 / 某物」（D43）。
        前作的摘要、原文按视图是可以继承的，但里面会点名没引入的配角；继承内容，不继承人。
        凡是把别部写出来的文字（摘要、卷宗、上一章原文、工具读到的段落）放进模型输入，都先过一遍这里。"""
        return self.scrubber()(text)

    def scrubber(self):
        """scrub 的批量版：实体表只查一次，返回 text -> text。循环里抹很多段文字时用。"""
        if self.view is None:
            return lambda text: text
        hidden, shown = [], set()
        for e in self.db.q("SELECT id, kind, name, aliases, scope, owner_id FROM entities"):
            names = [n for n in [e["name"], *json.loads(e["aliases"])] if n]
            if self._ent_ok(e):
                shown.update(names)
            else:
                hidden += [(n, self.PLACEHOLDER.get(e["kind"], "某物")) for n in names]
        # 长名先换；视图内某个名字里包含的短名不换（不能把「林寒」里的「林」也换掉）
        pairs = [(n, ph) for n, ph in sorted(hidden, key=lambda x: -len(x[0])) if not any(n in v for v in shown)]

        def run(text):
            for n, ph in pairs:
                text = text.replace(n, ph) if text else text
            return text
        return run

    # ---------- 世界规则 ----------
    def set_realms(self, realms: list[str]):
        for rank, name in enumerate(realms):
            self.db.x("INSERT OR REPLACE INTO world_rules(kind, key, value, rank) VALUES ('realm', ?, ?, ?)",
                      name, name, rank)

    def realms(self) -> list[str]:
        return [r["key"] for r in self.db.q("SELECT key FROM world_rules WHERE kind = 'realm' ORDER BY rank")]

    def realm_rank(self, value: str) -> int | None:
        """境界值允许带层数（「练气三层」）：取能匹配上的最长境界名作为大境界。"""
        best = None
        for r in self.db.q("SELECT key, rank FROM world_rules WHERE kind = 'realm'"):
            if value and value.startswith(r["key"]) and (best is None or len(r["key"]) > len(best[0])):
                best = (r["key"], r["rank"])
        return best[1] if best else None

    def rules(self, kind=None) -> list:
        if kind:
            return self.db.q("SELECT * FROM world_rules WHERE kind = ? ORDER BY rank, key", kind)
        return self.db.q("SELECT * FROM world_rules ORDER BY kind, rank, key")

    # ---------- 增量与重放 ----------
    def add_delta(self, ch, entity, slot, op, value=None, key="", *, version=None, quote=None, pid=None,
                  source="extract", days=None) -> int:
        cur = self.db.x("INSERT INTO deltas(ch, version, entity, slot, key, op, value, days, quote, pid, source) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        ch, version, entity, slot, key or "", op, value, days, quote, pid, source)
        return cur.lastrowid

    def void(self, delta_id, reason):
        self.db.x("UPDATE deltas SET void = 1, void_reason = ? WHERE id = ?", reason, delta_id)

    def live_deltas(self, upto_ch=None):
        """参与重放的增量：未作废，并且要么不挂版本（bible / 裁决 / 手动），要么属于某章的当前定稿版本。
        草稿的增量从不参与重放：草稿只拿来和 canon 比对，不写入 canon（不变量 3）。
        按故事顺序（seq）排列；重放的「谁关闭谁」全靠这个顺序，所以永远用全局时间轴，不看视图。"""
        seq = h.story_seq(self.db)
        rows = self.db.q("SELECT d.* FROM deltas d LEFT JOIN chapters c ON c.ch = d.ch "
                         "WHERE d.void = 0 AND (d.version IS NULL OR (d.version = c.current AND c.final = 1))")
        if upto_ch is not None:
            rows = [d for d in rows if seq(d["ch"]) <= seq(upto_ch)]
        return sorted(rows, key=lambda d: (seq(d["ch"]), SOURCE_RANK.get(d["source"], 2), d["id"]))

    def replay(self):
        """全量重建 facts。100 章、几千条增量，重建一次是毫秒级，没必要做增量维护。
        改了时间轴（move_book）或章节归属（assign_chapters）之后也必须重放：先后变了，关闭关系就变了。"""
        book_of = {r["ch"]: r["book_id"] for r in
                   self.db.q("SELECT c.ch, v.book_id FROM chapters c JOIN volumes v ON v.id = c.volume_id")}
        with self.db.tx():
            self.db.x("DELETE FROM facts")
            open_: dict[tuple, int] = {}
            for d in self.live_deltas():
                k = (d["entity"], d["slot"], d["key"])
                if k in open_:  # 同一槽位的新状态（或 end）关闭旧状态
                    self.db.x("UPDATE facts SET to_ch = ?, end_delta = ? WHERE id = ?", d["ch"], d["id"], open_.pop(k))
                if d["op"] == "set":
                    self.db.x("INSERT INTO facts(id, entity, slot, key, value, days, from_ch, book_id) "
                              "VALUES (?,?,?,?,?,?,?,?)", d["id"], d["entity"], d["slot"], d["key"], d["value"],
                              d["days"], d["ch"], book_of.get(d["ch"], h.DEFAULT_BOOK))
                    open_[k] = d["id"]

    def state_after(self, ch, entity=None, slot=None) -> list:
        sql, args = "SELECT * FROM facts WHERE 1 = 1", []
        if entity:
            sql, args = sql + " AND entity = ?", args + [entity]
        if slot:
            sql, args = sql + " AND slot = ?", args + [slot]
        if self.view is None:
            # 作者视角：故事时间线上第 ch 章结束时的全局状态，半开区间 [seq(from), seq(to)) 包含 seq(ch)
            seq = self.seq_fn()
            cur = seq(ch)
            return [f for f in self.db.q(sql + " ORDER BY entity, slot, key", *args)
                    if seq(f["from_ch"]) <= cur and (f["to_ch"] is None or seq(f["to_ch"]) > cur)]
        ok = self._visible_entities()
        return [f for f in self.db.q(sql + " ORDER BY entity, slot, key", *args)
                if f["entity"] in ok and self.view.fact_past(f["from_ch"], ch)
                and not (f["to_ch"] is not None and self.view.fact_past(f["to_ch"], ch))]

    def end_constraints(self) -> dict[tuple, dict]:
        """前传的终点约束（D38）：{(entity, slot): delta}，只给检测器用，不进 context pack（那就剧透了）。
        取时间轴上更晚的部里、本视图可见实体的单调槽位第一次被设定的值。设定集（ch ≤ 0）描述的是第一部
        开头的状态，所以当第一部比本部晚时，它也算约束。这里刻意越过视图读取更晚的部，所以只能用于检测。"""
        if self.view is None:
            return {}
        later = {b for b, o in self.view.timeline.items() if o > self.view.timeline.get(self.view.book_id, 0)}
        first = self.db.one("SELECT id FROM books ORDER BY seq LIMIT 1")
        bible_later = first is not None and first["id"] in later
        ok = self._visible_entities()
        out = {}
        for d in self.live_deltas():   # 已按故事顺序排好，第一条就是最早的
            if d["op"] != "set" or d["slot"] not in MONOTONE or d["entity"] not in ok:
                continue
            is_later = (d["ch"] <= 0 and bible_later) or (d["ch"] > 0 and self.view.book_of.get(d["ch"]) in later)
            if is_later:
                out.setdefault((d["entity"], d["slot"]), d)
        return out

    def appears_later(self, entity) -> bool:
        """这个实体在时间轴上更晚的部里还有任何状态变化（说明那时还活着）。前传写死他就冲突（D38）。"""
        if self.view is None:
            return False
        later = {b for b, o in self.view.timeline.items() if o > self.view.timeline.get(self.view.book_id, 0)}
        return any(self.view.book_of.get(d["ch"]) in later and not (d["slot"] == "生死" and d["value"] in DEAD)
                   for d in self.live_deltas() if d["entity"] == entity and d["ch"] > 0)

    def _visible_entities(self) -> set:
        return {e["id"] for e in self.db.q("SELECT id, scope, owner_id FROM entities") if self._ent_ok(e)}

    def fact(self, fact_id):
        return self.db.one("SELECT * FROM facts WHERE id = ?", fact_id)

    def delta(self, delta_id):
        return self.db.one("SELECT * FROM deltas WHERE id = ?", delta_id)

    def timeline(self, entity) -> list:
        if self.entity(entity) is None:
            return []
        seq = self.seq_fn()
        rows = self.db.q("SELECT * FROM facts WHERE entity = ? ORDER BY slot, key", entity)
        return sorted(rows, key=lambda f: seq(f["from_ch"]))   # 稳定排序：同一 seq 内保持 slot, key 顺序

    def story_day(self, ch) -> int | None:
        """已定稿的章节用抽取出的天数；正在写的章节还没有，就用细纲里计划的天数。"""
        if ch <= 0:
            return 0
        if self.view is not None and self.view.book_of.get(ch, self.view.book_id) != self.view.book_id:
            return None   # 他部的故事天数与本部不在同一计时起点，不参与天数差计算
        row = self.db.one("SELECT story_day FROM chapters WHERE ch = ?", ch)
        if row and row["story_day"] is not None:
            return row["story_day"]
        plan = self.db.one("SELECT body FROM plans WHERE kind = 'ch_plan' AND ch = ?", ch)
        return json.loads(plan["body"]).get("story_day") if plan else None

    def describe(self, f, now_ch=None) -> str:
        """一条事实的人类可读形式。context pack、约束扫描、Router 的查询回答共用。"""
        slot = f"{f['slot']}[{self.label(f['key']) if f['key'] else ''}]" if f["key"] else f["slot"]
        value = self.label(f["value"]) if f["slot"] in ("位置",) else f["value"]
        text = f"{self.label(f['entity'])} · {slot} = {value}（第{f['from_ch']}章起"
        if now_ch is not None:
            a, b = self.story_day(f["from_ch"]), self.story_day(now_ch)
            if a is not None and b is not None:
                text += f"，至今约 {b - a} 天"
        if f["days"]:
            text += f"，预计持续 {f['days']} 天"
        return text + "）"

    # ---------- 伏笔 ----------
    def add_thread(self, id_, title, plant_ch, payoff_ch, *, book_id=None, scope="book", planned_payoff_book=None):
        """book_id 默认取埋设章所在的部：以前一律落到默认部 b1，多部时别的部就看不到自己登记的线索。"""
        book_id = book_id or h.book_for_ch(self.db, plant_ch or 1)
        self.db.x("INSERT INTO threads(id, title, plant_ch, payoff_ch, book_id, scope, planned_payoff_book) "
                  "VALUES (?,?,?,?,?,?,?)", id_, title, plant_ch, payoff_ch, book_id, scope, planned_payoff_book)

    def thread_status(self, upto_ch) -> dict[str, dict]:
        """线索状态从当前定稿版本的事件推出来，章节一改版本，状态自动跟着变。"""
        out = {t["id"]: {"id": t["id"], "title": t["title"], "plant_ch": t["plant_ch"], "payoff_ch": t["payoff_ch"],
                         "book_id": t["book_id"], "scope": t["scope"], "planned_payoff_book": t["planned_payoff_book"],
                         "status": t["status"], "planted": None, "resolved": None, "advanced": []}
               for t in self.db.q("SELECT * FROM threads") if self.view is None or self.view.thread_ok(t)}
        seq = self.seq_fn()
        rows = self.db.q("SELECT e.* FROM thread_events e JOIN chapters c ON c.ch = e.ch AND c.current = e.version "
                         "WHERE c.final = 1 ORDER BY e.id")
        for e in sorted(rows, key=lambda e: seq(e["ch"])):   # 「首次落地」按故事顺序算
            s = out.get(e["thread"])
            if not s or not self.past_ch(e["ch"], upto_ch):
                continue
            if e["kind"] == "resolve":
                if s["planted"] is None:
                    s["planted"] = e["ch"]
                s["resolved"] = e["ch"]
            elif s["planted"] is None:  # 首次在正文落地（即便模型标成 advance）也算完成埋设
                s["planted"] = e["ch"]
            elif e["kind"] == "advance" or e["ch"] != s["planted"]:
                s["advanced"].append(e["ch"])
        return out

    def threads_due(self, ch, window=3) -> list[dict]:
        """写第 ch 章前要提醒的线索：本章计划埋设的，以及计划在接下来 window 章内回收、但还没回收的。"""
        due = []
        for s in self.thread_status(ch - 1).values():
            if s["status"] != "open":
                continue
            if s["planted"] is None and s["plant_ch"] == ch:
                due.append({**s, "todo": "plant"})
            elif s["planted"] is not None and s["resolved"] is None and s["payoff_ch"] is not None \
                    and ch <= s["payoff_ch"] <= ch + window:
                due.append({**s, "todo": "resolve" if s["payoff_ch"] == ch else "approach"})
        return due

    def thread_problems(self, ch) -> list[dict]:
        """第 ch 章定稿后由代码催办：计划了却没埋、到期还没回收。"""
        probs = []
        here = self.view.book_id if self.view is not None else h.book_for_ch(self.db, ch)
        for s in self.thread_status(ch).values():
            if s["status"] != "open":
                continue
            if s["planted"] is None and s["plant_ch"] is not None and s["plant_ch"] <= ch and s["book_id"] == here:
                probs.append({**s, "problem": "unplanted"})
            elif s["resolved"] is None and s["payoff_ch"] is not None and s["payoff_ch"] <= ch and self._due_here(s, here):
                probs.append({**s, "problem": "overdue"})
        return probs

    @staticmethod
    def _due_here(s, here) -> bool:
        """book 级线索在本部到期；series 级的只在计划收束的那一部按回收章催办（D41），没定哪部就不催。"""
        if s["scope"] == "series":
            return s["planned_payoff_book"] == here
        return s["book_id"] == here

    def open_book_threads(self, book_id) -> list[dict]:
        """部末还没收的 book 级线索（D41）：每条都要作者二选一——收掉，或升级成 series 级。"""
        st = self.thread_status(10 ** 9)
        return [s for s in st.values() if s["book_id"] == book_id and s["scope"] == "book"
                and s["status"] == "open" and s["resolved"] is None]