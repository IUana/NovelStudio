"""持久化状态机（D1、D24）：主流程由代码决定，不交给 LLM。

  IDEA → AWAIT_BIBLE → OUTLINE → AWAIT_OUTLINE → ┌ CH_PLAN → AWAIT_PLAN → DRAFT → CHECK ⇄ REVISE → FINALIZE → EXTRACT → AWAIT_CANON → NEXT ┐ → DONE
                                                   └──────────────────────────────────── 下一章 ◀──────────────────────────────────────┘
  CHECK 遇到 human / 轮次用完 / 问题数不降 → AWAIT_HUMAN

所有 AWAIT_* 都是审批点，能不能离开由 gates.py 的策略表决定（D30、D31）：人机协作全部等人，
自动值守全部放行（AWAIT_HUMAN 分情况，D33），从没选过模式的项目沿用基线（只有设定集、粗纲人审）。
每次离开审批点都在同一个事务里留一条 approvals（D34）。

每一步的写法都一样：先在事务外调模型（可能失败、可能很慢），再把「产出 + 状态转移」放进一个事务提交。
进程在任何时刻崩溃，重启后要么重做这一步，要么已经整步提交——不会出现「版本写了一半、状态没更新」。
这就是「at-least-once 的模型调用，exactly-once 的提交」。
"""
import json
import re
import time
from pathlib import Path

from . import extract as ex
from . import gates
from . import hierarchy as h
from .architect import BIBLE, OUTLINE, apply_bible, ch_plan_role
from .canon import Canon
from .context import build_pack, ensure_summaries, history_lines
from .db import DB
from .detect import detect
from .editor import triage
from .llmio import Metered, ask_json
from .scope import view_for
from .style import (
    derive_character_voices,
    export_book_style_to_library,
    format_architect_style,
    mount_style_asset,
    prefetch_style_rag,
    revise_style,
)
from .style_library import StyleLibrary
from .versions import Chapters
from .workers import make_toolbox, run_worker
from .writer import DRAFT, PATCH, patch_task

WAITING = {*gates.GATE_OF, "DONE"}
FIXABLE = ("patch", "rewrite")
BLOCKING = ("patch", "rewrite", "human")

ONBOARD_ROUTE_SYSTEM = """[task:onboard_route]
作者正在审阅「续写/重构思接管报告」（包含 bible 设定集与伏笔、style 文风与角色口吻档案、outline 后续章节粗纲）。
请判断作者的修改意见需要调整哪几个部分，只输出 JSON：{"targets": ["bible" | "style" | "outline"]}
规则：涉及人物/地点/世界规则/初始状态/伏笔表选 bible；涉及人称视角/叙述腔调/禁用词/角色说话口吻选 style；
涉及后续章节剧情走向或节奏安排选 outline（可多选，至少选一个）。"""


class Studio:
    def __init__(self, home, llm, *, n_chapters: int | None = None, target_chars=3000, max_rounds=2,
                 auto_approve=False, budget_chars=None, pack_budget=10_000, clock=time.time,
                 style_root: Path | None = None, embedder=None):
        self.home = Path(home)
        self.db = DB(self.home / "studio.db", clock)
        self.canon, self.chapters = Canon(self.db), Chapters(self.db)
        self.work_ch = None   # 当前正在处理的章（step 开头设置），只读工具据此确定世界视图
        self.llm = Metered(llm, self.db, budget_chars)
        self.style_lib = StyleLibrary(style_root or self.home.parent, embedder=embedder, clock=clock)
        self.toolbox = make_toolbox(self)
        if n_chapters is None:
            n_chapters = int(self.db.get("n_chapters") or 30)
        self.n, self.target, self.max_rounds = n_chapters, target_chars, max_rounds
        self.auto_approve, self.pack_budget = auto_approve, pack_budget
        self.db.x("INSERT OR IGNORE INTO machine(id, state, ch, round) VALUES (1, 'IDEA', 0, 0)")

    # ---------- 外部输入（API / CLI / Router 调用）----------
    def machine(self):
        return self.db.one("SELECT * FROM machine WHERE id = 1")

    def canon_for(self, ch: int) -> Canon:
        """写 / 检查第 ch 章时的世界视图（实体 scope、跨部可见性、故事时间截止）。
        处理某一章的代码一律用它，不要直接用 self.canon（那是不过滤的作者视角）。"""
        return self.canon.scoped(view_for(self.db, ch))

    def gate_policy(self) -> dict:
        """当前写作模式：{"preset", "gates"}。每次现读 kv，所以随时切换、下一个审批点生效（D32）。"""
        return gates.policy(self.db, self.auto_approve)

    def set_mode(self, preset: str, via: str = "api") -> dict:
        """切换写作模式。不打断正在执行的步骤；调用方（API / CLI）负责在切到自动时唤醒 runner。"""
        old = self.gate_policy()["preset"]
        gates.set_preset(self.db, preset)
        if old != preset:
            m = self.machine()
            self.db.log("mode_switch", frm=old, to=preset, state=m["state"], ch=m["ch"], via=via)
        return self.gate_policy()

    # ---------- 部（D42）：一部 = 一轮规划 ----------
    def book_range(self, book_id=None) -> tuple[int, int]:
        """某部的计划章节范围。老项目的第一部没有写范围：从第 1 章到全书章数 n。"""
        b = h.book(self.db, book_id or h.active_book(self.db))
        return b["first_ch"] or 1, b["last_ch"] or self.n

    def book_end(self) -> int:
        return self.book_range()[1]

    def _outline_task(self) -> dict:
        """当前部的粗纲任务。第一部和以前一样；系列里新开的部额外带上前作提要、开头状态、跨部线索和可引入的配角。
        这些都经过新部的世界视图过滤：前传拿不到后传的提要和状态（D38）。"""
        bid = h.active_book(self.db)
        first, last = self.book_range(bid)
        task = {"bible": self.plan("bible"), "n_chapters": last}
        if first > 1:
            b = h.book(self.db, bid)
            canon = self.canon_for(first)
            task["from_ch"] = first
            task["book"] = {"title": b["title"], "continuity_mode": b["continuity_mode"],
                            "brief": self.db.get(f"book_brief:{bid}") or ""}
            task["previous_books"] = [line[2:] for line in history_lines(self, first)]
            mains = [e["id"] for e in canon.entities() if e["tier"] == "main" and e["kind"] == "character"]
            task["state_at_start"] = [canon.describe(f) for e in mains for f in canon.state_after(first - 1, e)]
            task["series_threads"] = [{"id": t["id"], "title": t["title"]} for t in canon.threads()
                                      if t["scope"] == "series" and t["status"] == "open"]
            task["cast_candidates"] = [{"id": e["id"], "name": e["name"], "from_book": e["owner_id"]}
                                       for e in self.db.q("SELECT * FROM entities WHERE scope = 'book' AND owner_id != ? "
                                                          "ORDER BY owner_id, id", bid)]
            task["existing_threads"] = [r["id"] for r in self.db.q("SELECT id FROM threads")]
        if craft := format_architect_style(self):
            task["style_craft"] = craft
        return task

    def _save_book_outline(self, out: dict):
        """本部粗纲并进全书粗纲（plans.outline，按章号查的地方都不用改），附加信息存在 book_outline:{部}。"""
        bid = h.active_book(self.db)
        first, last = self.book_range(bid)
        cur = (self.plan("outline") or {}).get("chapters", [])
        merged = sorted([c for c in cur if not first <= c["ch"] <= last] + out["chapters"], key=lambda c: c["ch"])
        self._save_plan("outline", 0, {**(self.plan("outline") or {}), "chapters": merged}, approved=0)
        self._save_plan(f"book_outline:{bid}", 0, out, approved=0)

    def _apply_book_outline(self):
        """粗纲批准后落地：分卷（D42）、引入名单（D37）、本部登记的线索（D41）。重复执行结果不变。"""
        bid = h.active_book(self.db)
        out = self.plan(f"book_outline:{bid}") or {}
        if out.get("volumes"):
            h.plan_volumes(self.db, bid, out["volumes"])
        if out.get("cast_import"):
            h.add_cast(self.db, bid, out["cast_import"])
        for t in out.get("threads") or []:
            self.db.x("INSERT INTO threads(id, title, plant_ch, payoff_ch, book_id, scope, planned_payoff_book) "
                      "VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title = excluded.title, "
                      "plant_ch = excluded.plant_ch, payoff_ch = excluded.payoff_ch, scope = excluded.scope, "
                      "planned_payoff_book = excluded.planned_payoff_book",
                      t["id"], t["title"], t["plant_ch"], t.get("payoff_ch"), bid, t.get("scope", "book"),
                      t.get("planned_payoff_book"))
        self.db.x("UPDATE plans SET approved = 1 WHERE kind = ?", f"book_outline:{bid}")

    def start_book(self, title: str, n_chapters: int, *, before: str | None = None, after: str | None = None,
                   continuity_mode: str = "sequential", brief: str = "") -> str:
        """新开一部（D42）：选它在时间线上的位置和 continuity_mode，然后进 OUTLINE → AWAIT_OUTLINE。
        只能在上一部写完（DONE）、且上一部的 book 级线索都处理完之后开。"""
        m = self.machine()
        if m["state"] != "DONE":
            raise ValueError(f"当前这部还没写完（状态 {m['state']}），写完后才能新开一部")
        if n_chapters < 1:
            raise ValueError("新的一部至少要有 1 章")
        cur = h.active_book(self.db)
        pending = self.canon.open_book_threads(cur)
        if pending:
            names = "、".join(f"「{t['title']}」" for t in pending)
            raise ValueError(f"上一部还有 {len(pending)} 条没收的线索：{names}；请先收掉，或升级成跨部（series）线索")
        with self.db.tx():
            for b in self.db.q("SELECT id FROM books WHERE first_ch IS NULL"):   # 老项目补上范围
                r = self.db.one("SELECT MIN(c.ch) AS a, MAX(c.ch) AS z FROM chapters c JOIN volumes v "
                                "ON v.id = c.volume_id WHERE v.book_id = ?", b["id"])
                a, z = (r["a"] or 1, r["z"] or 0)
                if b["id"] == cur:
                    z = max(z, self.n)
                h.set_book_range(self.db, b["id"], a, z)
            top = max(self.db.one("SELECT COALESCE(MAX(ch), 0) AS n FROM chapters")["n"],
                      self.db.one("SELECT COALESCE(MAX(last_ch), 0) AS n FROM books")["n"],
                      max([c["ch"] for c in (self.plan("outline") or {}).get("chapters", [])], default=0))
            first, last = top + 1, top + n_chapters
            bid = h.add_book(self.db, title, continuity_mode=continuity_mode, before=before, after=after)
            h.set_book_range(self.db, bid, first, last)
            self.db.x("UPDATE volumes SET first_ch = ?, last_ch = ? WHERE id = ?", first, last, f"{bid}v1")
            h.set_active_volume(self.db, f"{bid}v1")
            self.n = last
            self.db.put("n_chapters", last)
            self.db.put(f"book_brief:{bid}", brief)
            self._set("OUTLINE", ch=first - 1, round=0, version=None, note=f"新开一部《{title}》")
            self.db.log("book_start", book=bid, title=title, first=first, last=last, mode=continuity_mode)
        return bid

    def close_thread(self, tid: str, note: str = ""):
        """部末处理没收的 book 级线索之一：作者判定收掉（D41），不再催办。"""
        with self.db.tx():
            if not self.db.x("UPDATE threads SET status = 'closed' WHERE id = ?", tid).rowcount:
                raise ValueError(f"没有线索 {tid}")
            self.db.x("UPDATE issues SET status = 'ruled', ruling = ? WHERE kind = 'thread_end' AND key = ?",
                      note or "closed", f"thread_end:{tid}")

    def promote_thread(self, tid: str, payoff_book: str | None = None):
        """部末处理之二：升级成 series 级，留给后面的部回收（D41）。"""
        with self.db.tx():
            if not self.db.x("UPDATE threads SET scope = 'series', planned_payoff_book = ? WHERE id = ?",
                             payoff_book, tid).rowcount:
                raise ValueError(f"没有线索 {tid}")
            self.db.x("UPDATE issues SET status = 'ruled', ruling = 'promoted' WHERE kind = 'thread_end' AND key = ?",
                      f"thread_end:{tid}")

    def is_auto(self) -> bool:
        """兼容旧接口（API 的 gate_mode 字段）：当前是不是自动值守 / 批处理。"""
        return self.gate_policy()["preset"] in ("autopilot", "batch")

    def start(self, idea: str, *, style_asset_id: str | None = None):
        self.db.put("idea", idea)
        if style_asset_id:
            asset = self.style_lib.get_asset(style_asset_id)
            if not asset:
                raise ValueError(f"找不到要挂载的文风卡：{style_asset_id}")
            card = json.loads(json.dumps(asset["card"]))
            profile = {
                **card,
                "source_kind": asset["source_kind"],
                "asset_id": asset["id"],
                "asset_name": asset["name"],
                "rag_enabled": bool(asset.get("rag_enabled")),
                "character_voices": [],
            }
            self._save_plan("style", 0, profile, approved=1)

    async def mount_style(self, asset_id: str, *, blend: bool = False) -> dict:
        return await mount_style_asset(self, asset_id, blend=blend, derive_voices=True)

    async def export_style_asset(self, *, name: str = "", tags: list[str] | None = None) -> dict:
        return await export_book_style_to_library(self, name=name, tags=tags)

    def approve(self, kind: str):
        if kind == "plan":
            m = self.machine()
            if m["state"] != "AWAIT_PLAN":
                raise ValueError("当前不在等待批准细纲的状态（AWAIT_PLAN）")
            self.db.x("UPDATE plans SET approved = 1 WHERE kind = 'ch_plan' AND ch = ?", m["ch"])
        elif kind == "onboard":
            # 导入还在后台跑时（设定集 / 抽取 / 粗纲没做完）不能提前确认，否则续写会从半成品开始
            if self.machine()["state"] != "AWAIT_ONBOARD":
                raise ValueError("当前不在等待确认接管的状态（AWAIT_ONBOARD）")
            self.db.put("onboard_approved", True)
            self.db.x("UPDATE plans SET approved = 1 WHERE ch = 0 AND kind IN ('bible', 'outline', 'style')")
        else:
            self.db.x("UPDATE plans SET approved = 1 WHERE kind = ? AND ch = 0", kind)

    def decide(self, decision: str):
        """AWAIT_HUMAN 时作者的决定：accept（带着问题定稿）/ revise（再修一轮）/ recheck（手改或裁决后重新检测）。"""
        m = self.machine()
        if decision == "revise" and m["version"] and not self.issues(m["version"], FIXABLE):
            human = self.issues(m["version"], ("human",))
            if human:
                ids = ", ".join(f"#{i['id']}" for i in human)
                raise ValueError(f"当前没有可自动修订的 patch/rewrite 问题，仍有待拍板的 human 问题（{ids}）；"
                                 f"请先用 rule 裁决或用 instruct 指定修改方案，再执行 decide revise")
            raise ValueError("当前没有可自动修订的开放问题；请用 decide accept 定稿或 decide recheck 重检")
        self.db.put(f"decision:{m['ch']}:{m['version']}", decision)

    def replan(self, feedback: str = "", beat_notes: dict | None = None):
        """AWAIT_PLAN 时作者要求重新生成本章细纲：回到 CH_PLAN，下一步重新调 Architect。
        带了意见或逐节拍批注，就连同被退回的这版细纲一起交给 Architect（只用这一次，生成成功后清掉）；
        不带就是单纯换一版。"""
        m = self.machine()
        if m["state"] != "AWAIT_PLAN":
            raise ValueError("当前不在等待批准细纲的状态（AWAIT_PLAN）")
        notes = {str(k): str(v).strip() for k, v in (beat_notes or {}).items() if str(v or "").strip()}
        with self.db.tx():
            if (feedback or "").strip() or notes:
                self.db.put(f"replan_feedback:{m['ch']}", {"feedback": (feedback or "").strip(), "beat_notes": notes})
            self._set("CH_PLAN", note="作者要求重新生成细纲")

    def pending_canon(self) -> list:
        """AWAIT_CANON 时待作者核准的本章抽取增量（带 delta id，取消勾选时按 id 提交）。"""
        m = self.machine()
        return self.db.q("SELECT * FROM deltas WHERE ch = ? AND version = ? AND source = 'extract' ORDER BY id",
                         m["ch"], m["version"])

    def commit_canon(self, rejections: list[dict] = ()) -> int:
        """回灌核准（D35）：rejections = [{"delta_id", "reason"}]，reason ∈ extract_error / unimportant。
        取消勾选就是判它为抽取误报——作者如果其实是不想要这段剧情，应该去改正文，而不是在这里取消。
        被拒的增量软删除（void）并记下 rejected_by=human，重抽同一章时会被自动沿用（见 extract.apply）。"""
        m = self.machine()
        if m["state"] != "AWAIT_CANON":
            raise ValueError("当前不在等待核准回灌的状态（AWAIT_CANON）")
        ids = {d["id"] for d in self.pending_canon()}
        for r in rejections:
            if int(r["delta_id"]) not in ids:
                raise ValueError(f"增量 #{r['delta_id']} 不属于第 {m['ch']} 章这次的抽取结果")
            if r.get("reason") not in gates.REJECT_REASONS:
                raise ValueError(f"取消勾选必须选理由：{' / '.join(gates.REJECT_REASONS)}")
        with self.db.tx():
            for r in rejections:
                self.db.x("UPDATE deltas SET void = 1, void_reason = ?, rejected_by = 'human', reject_reason = ? "
                          "WHERE id = ?", f"回灌取消：{r['reason']}", r["reason"], int(r["delta_id"]))
            self.canon.replay()
            self.db.put(f"canon_ok:{m['ch']}:{m['version']}", len(rejections))
        return len(rejections)

    def plan(self, kind, ch=0) -> dict | None:
        row = self.db.one("SELECT body FROM plans WHERE kind = ? AND ch = ?", kind, ch)
        return json.loads(row["body"]) if row else None

    def _set(self, state, **kw):
        cols = {"state": state, **kw}
        self.db.x(f"UPDATE machine SET {', '.join(f'{k} = ?' for k in cols)} WHERE id = 1", *cols.values())

    def _save_plan(self, kind, ch, body, approved=0):
        self.db.x("INSERT INTO plans(kind, ch, body, approved) VALUES (?,?,?,?) ON CONFLICT(kind, ch) DO UPDATE "
                  "SET body = excluded.body, approved = excluded.approved",
                  kind, ch, json.dumps(body, ensure_ascii=False), approved)

    # ---------- 驱动 ----------
    async def step(self) -> str:
        m = self.machine()
        if m["state"] in WAITING and not self._can_leave(m):
            return m["state"]
        self.work_ch = m["ch"] or None
        await getattr(self, f"_s_{m['state'].lower()}")(m)
        self.db.x("UPDATE machine SET heartbeat = ? WHERE id = 1", self.db.clock())
        return self.machine()["state"]

    def _human_done(self, m) -> bool:
        """作者在这个审批点亲手放行了吗。"""
        s = m["state"]
        if s == "AWAIT_ONBOARD":
            return bool(self.db.get("onboard_approved"))
        if s in ("AWAIT_BIBLE", "AWAIT_OUTLINE"):
            row = self.db.one("SELECT approved FROM plans WHERE kind = ? AND ch = 0", s[6:].lower())
            return bool(row and row["approved"])
        if s == "AWAIT_PLAN":
            row = self.db.one("SELECT approved FROM plans WHERE kind = 'ch_plan' AND ch = ?", m["ch"])
            return bool(row and row["approved"])
        if s == "AWAIT_CANON":
            return self.db.get(f"canon_ok:{m['ch']}:{m['version']}") is not None
        if s == "AWAIT_HUMAN":
            return self.db.get(f"decision:{m['ch']}:{m['version']}") is not None
        return False

    def _auto_release(self, m) -> bool:
        """策略表允许自动放行吗。AWAIT_HUMAN 在自动值守下分情况：修订耗尽 / 问题数不降可以带问题定稿，
        Editor 判 human 的硬停（D33）；没记下原因的一律按硬停处理，宁可多停一次。"""
        policy = self.gate_policy()["gates"][gates.GATE_OF[m["state"]]]
        if m["state"] != "AWAIT_HUMAN":
            return policy == "auto"
        if policy == "always":
            return True
        return policy == "auto" and self.db.get(f"human_reason:{m['ch']}:{m['version']}") in gates.HUMAN_AUTO_OK

    def _can_leave(self, m) -> bool:
        if m["state"] not in gates.GATE_OF:
            return False
        return self._human_done(m) or self._auto_release(m)

    def _release(self, m, note=None) -> str:
        """离开审批点时留痕（D34），返回放行人。必须在状态转移的同一个事务里调用。"""
        by = "human" if self._human_done(m) else "auto"
        gates.record(self.db, gates.GATE_OF[m["state"]], m, by, self.gate_policy()["preset"], note)
        return by

    async def run_until_blocked(self, max_steps=10_000) -> str:
        for _ in range(max_steps):
            if self.db.get("paused"):
                return "PAUSED"
            before = self.machine()["state"]
            after = await self.step()
            if after in WAITING and after == before:
                return after
        return self.machine()["state"]

    async def run_tasks(self) -> int:
        """执行 Router 确认过的任务（status=queued）。Router 自己从不执行任务。"""
        from .router import execute
        n = 0
        for t in self.db.q("SELECT * FROM tasks WHERE status = 'queued' ORDER BY id"):
            try:
                result = await execute(self, t["kind"], json.loads(t["payload"]))
                self.db.x("UPDATE tasks SET status = 'done', result = ? WHERE id = ?",
                          json.dumps(result, ensure_ascii=False), t["id"])
            except Exception as e:  # 任务失败不能拖垮主流程
                self.db.x("UPDATE tasks SET status = 'failed', result = ? WHERE id = ?", repr(e), t["id"])
            n += 1
        return n

    # ---------- 各状态 ----------
    async def _s_idea(self, m):
        idea = self.db.get("idea")
        if not idea:
            return
        bible = await run_worker(self, BIBLE, {"idea": idea, "n_chapters": self.n}, task_id="bible")
        with self.db.tx():
            self._save_plan("bible", 0, bible)
            self._set("AWAIT_BIBLE")

    async def _s_await_bible(self, m):
        with self.db.tx():
            apply_bible(self, self.plan("bible"))
        cur_style = self.plan("style")
        if cur_style and not cur_style.get("character_voices"):
            await derive_character_voices(self, cur_style)
        with self.db.tx():
            self._release(m)
            self.db.x("UPDATE plans SET approved = 1 WHERE kind = 'bible'")
            self._set("OUTLINE")

    async def _s_outline(self, m):
        first = self.book_range()[0]
        if first > 1:
            await ensure_summaries(self, first)   # 前作的部摘要要先备好，粗纲任务里要用
        out = await run_worker(self, OUTLINE, self._outline_task(), task_id=f"outline-{h.active_book(self.db)}")
        with self.db.tx():
            self._save_book_outline(out)
            self._set("AWAIT_OUTLINE")

    async def _s_await_outline(self, m):
        with self.db.tx():
            self._release(m)
            self.db.x("UPDATE plans SET approved = 1 WHERE kind = 'outline'")
            self._apply_book_outline()
            self._set("CH_PLAN", ch=self.book_range()[0], round=0, version=None, note=None)

    async def _s_await_onboard(self, m):
        onboard = self.db.get("onboard") or {}
        start_ch = int(onboard.get("start_ch") or (m["ch"] + 1))
        with self.db.tx():
            self._release(m)
            self.db.x("UPDATE plans SET approved = 1 WHERE ch = 0 AND kind IN ('bible', 'outline', 'style')")
            self.db.put("onboard_approved", True)
            if start_ch > self.n:
                self._set("DONE", note=None)
            else:
                self._set("CH_PLAN", ch=start_ch, round=0, version=None, note=None)

    async def _s_ch_plan(self, m):
        ch, canon = m["ch"], self.canon_for(m["ch"])
        await ensure_summaries(self, ch)
        lines = {c["ch"]: c for c in self.plan("outline")["chapters"]}
        ents = canon.entities()
        mains = [e["id"] for e in ents if e["tier"] == "main" and e["kind"] == "character"]
        locations = [{"id": e["id"], "name": e["name"], "aliases": json.loads(e["aliases"])}
                     for e in ents if e["kind"] == "location"]
        characters = [{"id": e["id"], "name": e["name"], "aliases": json.loads(e["aliases"])}
                      for e in sorted((e for e in ents if e["kind"] == "character"), key=lambda e: (e["tier"], e["id"]))]
        all_threads = [{"id": t["id"], "title": t["title"]} for t in canon.threads()]
        arcs = [canon.scrub(line[2:]) for line in history_lines(self, ch)]   # 前作 / 前几卷 / 本卷十章卷宗（D40、D43）
        task = {"ch": ch, "outline_now": lines.get(ch), "outline_next": [lines[c] for c in (ch + 1, ch + 2) if c in lines],
                "locations": locations, "characters": characters, "all_threads": all_threads,
                "state": [canon.describe(f, ch) for e in mains for f in canon.state_after(ch - 1, e)],
                "threads_due": canon.threads_due(ch),
                "arcs": arcs,
                "recent": [canon.scrub(r["summary"]) for r in canon.final_summaries(ch, 3)],
                "min_story_day": canon.story_day(canon.prev_ch(ch) or 0) or 0}   # ch - 1 可能是别的部（D36）
        if craft := format_architect_style(self):
            task["style_craft"] = craft
        if fb := self.db.get(f"replan_feedback:{ch}"):
            task.update(rejected_plan=self.plan("ch_plan", ch), author_feedback=fb["feedback"],
                        beat_notes=fb["beat_notes"])
        plan = await run_worker(self, ch_plan_role(canon), task, task_id=f"ch{ch}-plan")
        with self.db.tx():
            self._save_plan("ch_plan", ch, plan, approved=0)   # 由 AWAIT_PLAN 按策略放行（D30）
            self.db.x("DELETE FROM kv WHERE key = ?", f"replan_feedback:{ch}")
            self._set("AWAIT_PLAN", round=0, version=None, note=None)

    async def _s_await_plan(self, m):
        with self.db.tx():
            self._release(m)
            self.db.x("UPDATE plans SET approved = 1 WHERE kind = 'ch_plan' AND ch = ?", m["ch"])
            self._set("DRAFT", round=0, version=None, note=None)

    async def _draft(self, ch, *, issues=(), reason="draft"):
        plan = self.plan("ch_plan", ch)
        await prefetch_style_rag(self, ch, plan)
        pack = build_pack(self, ch, self.pack_budget)
        task = {"ch": ch, "plan": plan, "context": pack.text, "target_chars": self.target,
                "fix_issues": [{"message": i["message"], "proposal": i["proposal"]} for i in issues]}
        out = await run_worker(self, DRAFT, task, task_id=f"ch{ch}-{reason}")
        return out, plan, pack

    async def _s_draft(self, m):
        ch = m["ch"]
        out, plan, pack = await self._draft(ch)
        with self.db.tx():
            vid = self.chapters.create(ch, out["paragraphs"], plan["scenes"], actor="writer", reason="draft")
            self.db.log("context_pack", ch=ch, version=vid, sections=pack.sections)
            self._set("CHECK", version=vid)

    def issues(self, vid, actions=BLOCKING, status=("open",)) -> list:
        qa, qs = ",".join("?" * len(actions)), ",".join("?" * len(status))
        return self.db.q(f"SELECT * FROM issues WHERE version = ? AND action IN ({qa}) AND status IN ({qs})",
                         vid, *actions, *status)

    async def _s_check(self, m):
        ch, vid, rnd = m["ch"], m["version"], m["round"]
        parent = self.chapters.version(vid)["parent"]
        cands = await detect(self, ch, vid)
        dismissed = {r["key"] for r in self.db.q(
            "SELECT key FROM issues WHERE ch = ? AND key IS NOT NULL AND "
            "(status = 'ruled' OR (status = 'accepted' AND ruling IS NOT NULL))", ch)}
        if dismissed:
            cands = [c for c in cands if c.key() not in dismissed]
        prev = self.issues(parent, FIXABLE) if rnd > 0 and parent else []
        if prev:
            # 定向复验 + 变更段重扫（D19）：只保留落在改动段落里的、或者和上一轮同一个问题的候选。
            # 没改动的段落上一轮已经查过，再报出来的多半是模型的随机性，不让它把闭环拖得收不了尾。
            changed = self.chapters.changed_pids(parent, vid)
            old_keys = {i["key"] for i in prev}
            cands = [c for c in cands if not c.blocking or set(c.pids) & changed or c.key() in old_keys]
        issues = await triage(self, ch, vid, cands, task_id=f"ch{ch}-v{vid}-triage")
        with self.db.tx():
            # 幂等：重跑这一步不会重复插入。已裁决 / 已接受的问题保留——裁决记录是误报集，也是抑制依据
            self.db.x("DELETE FROM issues WHERE version = ? AND status IN ('open', 'dropped')", vid)
            for i in issues:
                self.db.x("INSERT INTO issues(ch, version, kind, severity, action, edit_mode, pids, fact_ids, "
                          "canon_ops, quote, message, proposal, alt, status, key) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          ch, vid, i["kind"], i["severity"], i["action"], i.get("edit_mode", ""),
                          json.dumps(i["pids"], ensure_ascii=False), json.dumps(i["fact_ids"]),
                          json.dumps(i.get("canon_ops", []), ensure_ascii=False), i["quote"], i["message"],
                          i["proposal"], i.get("alt"), "dropped" if i["action"] == "drop" else "open", i["key"])
            new_keys = {i["key"] for i in issues if i["action"] in BLOCKING}
            for p in prev:
                self.db.x("UPDATE issues SET status = ? WHERE id = ?",
                          "unresolved" if p["key"] in new_keys else "fixed", p["id"])
            blocking = [i for i in issues if i["action"] in BLOCKING]
            if not blocking:
                self._set("FINALIZE")
            elif any(i["action"] == "human" for i in blocking):
                self._await_human(ch, vid, "editor_human", "Editor 认为需要作者决定")
            elif rnd >= self.max_rounds:
                self._await_human(ch, vid, "rounds_exhausted", f"修订 {rnd} 轮后仍有 {len(blocking)} 个问题")
            elif prev and len(blocking) >= len(prev):
                self._await_human(ch, vid, "not_decreasing", "问题数没有下降，停止自动修订")
            else:
                self._set("REVISE")

    def _await_human(self, ch, vid, reason, note):
        """进 AWAIT_HUMAN 时记下结构化原因：自动值守靠它决定能不能带问题定稿（D33），不去解析 note 文本。"""
        self.db.put(f"human_reason:{ch}:{vid}", reason)
        self._set("AWAIT_HUMAN", note=note)

    async def _s_revise(self, m):
        ch, vid = m["ch"], m["version"]
        todo = [dict(i, pids=json.loads(i["pids"]), fact_ids=json.loads(i["fact_ids"])) for i in self.issues(vid, FIXABLE)]
        if not todo:
            with self.db.tx():
                self.db.x("DELETE FROM kv WHERE key = ?", f"decision:{ch}:{vid}")
                if self.issues(vid, ("human",)):
                    self._await_human(ch, vid, "unresolved_human", "仍有未拍板的 human 问题，请先 rule 或 instruct")
                else:
                    self._set("FINALIZE", note=None)
            return
        if any(i["action"] == "rewrite" for i in todo) or not any(i["pids"] for i in todo):
            out, plan, _ = await self._draft(ch, issues=todo, reason=f"v{vid}-rewrite")
            new = lambda: self.chapters.create(ch, out["paragraphs"], plan["scenes"], parent=vid, actor="writer",
                                               reason="rewrite")
        else:
            out = await run_worker(self, PATCH, patch_task(self, ch, vid, todo), task_id=f"ch{ch}-v{vid}-patch")
            new = lambda: self.chapters.patch(vid, {p["pid"]: p["text"] for p in out["patches"]}, reason="patch")
        with self.db.tx():
            self._set("CHECK", version=new(), round=m["round"] + 1)

    async def _s_await_human(self, m):
        ch, vid = m["ch"], m["version"]
        decision = self.db.get(f"decision:{ch}:{vid}")
        auto = decision is None and self._auto_release(m)
        if auto:
            decision = "accept"
        with self.db.tx():
            if decision:
                self._release(m, note=self.db.get(f"human_reason:{ch}:{vid}") if auto else decision)
            if decision == "accept":
                if not (auto and self.gate_policy()["gates"]["human"] == "auto"):
                    self.db.x("UPDATE issues SET status = 'accepted' WHERE version = ? AND status = 'open'", vid)
                # 自动值守带问题定稿：问题保持 open，留给作者补审（D33、D34）；批处理沿用旧行为记为 accepted
                self._set("FINALIZE", note=None)
            elif decision == "revise":
                # 人工拍板后的修订只执行 1 轮自动修改 + 1 次安全复检；若复检仍有遗留则停回 AWAIT_HUMAN 展示 diff
                self._set("REVISE", round=max(0, self.max_rounds - 1), note=None)
            elif decision == "recheck":
                self._set("CHECK", round=0, note=None)

    async def _s_finalize(self, m):
        with self.db.tx():
            self.chapters.set_current(m["ch"], m["version"], final=True)
            self._set("EXTRACT")

    async def _s_extract(self, m):
        ch, vid = m["ch"], m["version"]
        result = await ex.extract(self, ch, vid)  # 草稿检测时抽过的话，这里直接命中缓存
        with self.db.tx():
            ex.apply(self, ch, vid, result)
            self.db.x("DELETE FROM issues WHERE ch = ? AND kind = 'thread'", ch)
            for p in self.canon_for(ch).thread_problems(ch):
                msg = (f"线索「{p['title']}」计划第{p['plant_ch']}章埋设，还没有埋" if p["problem"] == "unplanted"
                       else f"线索「{p['title']}」计划第{p['payoff_ch']}章回收，已超期")
                self.db.x("INSERT INTO issues(ch, version, kind, severity, action, message, status) "
                          "VALUES (?,?,?,?,?,?,?)", ch, vid, "thread", "medium", "none", msg, "open")
            self._set("AWAIT_CANON")   # 回灌核准（D30、D35）：下一章的细纲要等 canon 定下来再写

    async def _s_await_canon(self, m):
        with self.db.tx():
            n = self.db.get(f"canon_ok:{m['ch']}:{m['version']}")
            self._release(m, note=f"取消 {n} 条" if n else None)
            self._set("NEXT")

    async def _s_next(self, m):
        with self.db.tx():
            if m["ch"] >= self.book_end():
                # 一部写完（D41、D42）：没收的 book 级线索各开一个问题，作者在新开下一部之前二选一：收掉或升级成 series
                for t in self.canon.open_book_threads(h.active_book(self.db)):
                    key = f"thread_end:{t['id']}"
                    if not self.db.one("SELECT 1 FROM issues WHERE kind = 'thread_end' AND key = ?", key):
                        self.db.x("INSERT INTO issues(ch, version, kind, severity, action, message, status, key) "
                                  "VALUES (?,?,?,?,?,?,?,?)", m["ch"], m["version"], "thread_end", "medium", "none",
                                  f"这一部写完了，线索「{t['title']}」还没收：请收掉，或升级成跨部线索", "open", key)
                self._set("DONE")
            else:
                self._set("CH_PLAN", ch=m["ch"] + 1, round=0, version=None)

    # ---------- 人工裁决、拍板与手改 ----------
    def rule(self, issue_id: int, ruling: str, note: str = ""):
        """误报裁决与单条放行（D13）。resolved_implicitly：补一条结束增量；intentional：登记成线索；
        detector_error：同一章不再报并进入误报集；accept：仅放行这一条问题，不连坐放过同章其他问题。"""
        i = self.db.one("SELECT * FROM issues WHERE id = ?", issue_id)
        if not i:
            raise ValueError(f"没有 #{issue_id} 这条问题")
        with self.db.tx():
            if ruling == "resolved_implicitly":
                for fid in json.loads(i["fact_ids"]):
                    f = self.canon.fact(fid)
                    if f:
                        self.canon.add_delta(i["ch"] - 1, f["entity"], f["slot"], "end", key=f["key"],
                                             source="ruling", quote=note or None)
                self.canon.replay()
            elif ruling == "intentional":
                tid = f"t_ruling_{issue_id}"
                if not self.db.one("SELECT 1 FROM threads WHERE id = ?", tid):
                    self.canon.add_thread(tid, note or i["message"], i["ch"], self.book_end())
            elif ruling == "accept":
                self.db.x("UPDATE issues SET status = 'accepted', ruling = ? WHERE id = ?", note or "accept", issue_id)
                return
            elif ruling != "detector_error":
                raise ValueError(f"未知裁决 {ruling}")
            self.db.x("UPDATE issues SET status = 'ruled', ruling = ? WHERE id = ?", ruling, issue_id)

    def instruct(self, issue_id: int, proposal: str, *, action: str = "patch"):
        """作者对某条问题拍板修改方案（常用于把 human 问题转成 patch / rewrite 交给 Writer 执行）。"""
        if action not in FIXABLE:
            raise ValueError(f"action 必须是 {FIXABLE} 之一")
        if not (proposal or "").strip():
            raise ValueError("修改方案不能为空")
        i = self.db.one("SELECT * FROM issues WHERE id = ?", issue_id)
        if not i:
            raise ValueError(f"没有 #{issue_id} 这条问题")
        if action == "patch" and not json.loads(i["pids"]):
            action = "rewrite"
        self.db.x("UPDATE issues SET action = ?, edit_mode = ?, proposal = ?, status = 'open' WHERE id = ?",
                  action, action, proposal.strip(), issue_id)

    def apply_canon_ops(self, ops: list[dict], *, reason: str = "review"):
        if not ops:
            return
        with self.db.tx():
            for op in ops:
                kind = op["op"]
                if kind in ("set", "end"):
                    self.canon.add_delta(op["ch"], op["entity"], op["slot"], kind, op.get("value"),
                                         op.get("key", ""), source="ruling", quote=reason)
                elif kind == "void":
                    self.canon.void(op["delta_id"], reason)
                elif kind == "thread":
                    if not self.db.one("SELECT 1 FROM threads WHERE id = ?", op["id"]):
                        self.canon.add_thread(op["id"], op["title"], op["plant_ch"], op["payoff_ch"])
            self.canon.replay()

    def apply_review_decisions(self, decisions: dict[int, str]) -> str:
        """提交逐条审阅结果（issue_id -> 'approve' | 'ignore'），落盘设定变更并唤醒后台状态机。"""
        m = self.machine()
        ch, vid = m["ch"], m["version"]
        if m["state"] != "AWAIT_HUMAN" or not vid:
            raise ValueError("当前不在 AWAIT_HUMAN 状态")
        open_blk = self.issues(vid)
        has_text_edit = False
        has_canon_change = False
        with self.db.tx():
            for i in open_blk:
                choice = decisions.get(i["id"], decisions.get(str(i["id"]), "ignore"))
                if choice == "ignore":
                    self.db.x("UPDATE issues SET status = 'accepted', ruling = 'accept' WHERE id = ?", i["id"])
                    continue
                ops = json.loads(i["canon_ops"] or "[]")
                if ops:
                    self.apply_canon_ops(ops, reason=f"issue #{i['id']} 审阅拍板")
                    has_canon_change = True
                mode = i["edit_mode"] or (i["action"] if i["action"] in FIXABLE else "none" if ops else "patch")
                if mode == "patch" and not json.loads(i["pids"]):
                    mode = "rewrite"
                if mode in FIXABLE:
                    self.db.x("UPDATE issues SET action = ?, edit_mode = ?, status = 'open' WHERE id = ?",
                              mode, mode, i["id"])
                    has_text_edit = True
                else:
                    status = "ruled" if ops else "accepted"
                    ruling = "canon_plan" if ops else "accept"
                    self.db.x("UPDATE issues SET status = ?, ruling = ? WHERE id = ?", status, ruling, i["id"])
            overall = "revise" if has_text_edit else "recheck" if has_canon_change else "accept"
            self.db.put(f"decision:{ch}:{vid}", overall)
        return overall

    async def revise_bible(self, feedback: str) -> dict:
        if not (feedback or "").strip():
            raise ValueError("请输入对设定集的修改意见")
        task = {"idea": self.db.get("idea"), "n_chapters": self.n,
                "current_bible": self.plan("bible"), "author_feedback": feedback.strip()}
        bible = await run_worker(self, BIBLE, task, task_id="bible-revise")
        with self.db.tx():
            self._save_plan("bible", 0, bible, approved=0)
        return bible

    async def revise_outline(self, feedback: str) -> dict:
        if not (feedback or "").strip():
            raise ValueError("请输入对粗纲的修改意见")
        first, last = self.book_range()
        cur = self.plan(f"book_outline:{h.active_book(self.db)}") or self.plan("outline") or {}
        task = {**self._outline_task(), "author_feedback": feedback.strip(),
                "current_outline": {**cur, "chapters": [c for c in cur.get("chapters", []) if first <= c["ch"] <= last]}}
        out = await run_worker(self, OUTLINE, task, task_id="outline-revise")
        with self.db.tx():
            self._save_book_outline(out)
        return out

    async def import_project(self, *, manuscript: str | Path | None = None, outline_doc: str | Path | None = None,
                             prompt: str = "", total_chapters: int | None = None,
                             style_asset_id: str | None = None, blend_style: bool = True) -> dict:
        from .ingest import import_project
        return await import_project(self, manuscript=manuscript, outline_doc=outline_doc,
                                    prompt=prompt, total_chapters=total_chapters,
                                    style_asset_id=style_asset_id, blend_style=blend_style)

    async def revise_onboard(self, feedback: str) -> list[str]:
        """AWAIT_ONBOARD 阶段按自然语言意见定向修订 bible / style / 后续 outline，不动已导入的 1..K 章定稿数据。"""
        if not (feedback or "").strip():
            raise ValueError("请输入具体的修改意见")
        from .ingest import _reconcile_manuscript_threads, build_continuation_outline
        onboard = self.db.get("onboard") or {}
        K = int(onboard.get("written_ch") or 0)
        routed = await ask_json(self.llm, ONBOARD_ROUTE_SYSTEM,
                                f"模式：{onboard.get('mode', 'manuscript')}（已写 {K} 章，总计 {self.n} 章）\n"
                                f"作者修改意见：{feedback.strip()}", purpose="onboard_route")
        targets = [t for t in (routed.get("targets") or []) if t in ("bible", "style", "outline")]
        if not targets:
            targets = ["outline"]
        if "bible" in targets:
            bible = await self.revise_bible(feedback)
            with self.db.tx():
                apply_bible(self, bible)
                _reconcile_manuscript_threads(self, K)
                self._save_plan("bible", 0, bible, approved=1)
        if "style" in targets:
            await revise_style(self, feedback)
        if "outline" in targets:
            if K > 0:
                cur_future = [c for c in (self.plan("outline") or {}).get("chapters", []) if c["ch"] > K]
                await build_continuation_outline(
                    self, K, outline_material=onboard.get("outline_material", ""),
                    prompt=onboard.get("prompt", ""), current_future=cur_future, feedback=feedback,
                )
            else:
                await self.revise_outline(feedback)
        return targets

    def post_review(self, ch: int) -> dict:
        """事后补审（D34）：作者看过一章自动放行的结果，标记已补审，不阻塞后续写作。
        这里不改正文也不改 canon——要改的走编辑正文 / Router 改设定和影响修复（D20、D21），不另造修改通道。
        自动值守带问题定稿时留下的 open 问题（D33）视为作者看过并接受；不写 ruling，免得抑制以后改稿时的复检。"""
        row = self.db.one("SELECT current, final FROM chapters WHERE ch = ?", ch)
        if not row or not row["final"]:
            raise ValueError(f"第 {ch} 章还没定稿，不需要补审")
        vid = row["current"]
        pending = gates.auto_gates(self.db, ch, vid)
        if not pending:
            raise ValueError(f"第 {ch} 章没有自动放行的审批点，不需要补审")
        with self.db.tx():
            n = self.db.x("UPDATE issues SET status = 'accepted' WHERE version = ? AND status = 'open' "
                          "AND action != 'none'", vid).rowcount
            gates.record(self.db, gates.REVIEW, {"ch": ch, "version": vid}, "human", self.gate_policy()["preset"],
                         f"补审 {'/'.join(pending)}，接受遗留问题 {n} 条")
        return {"ch": ch, "version": vid, "gates": pending, "accepted": n}

    async def edit(self, ch: int, patches: dict[str, str], reason="manual") -> int:
        """作者手改段落。正在流程中的章节：生成新版本，等作者 decide('recheck')；已定稿的章节：直接成为新定稿并重抽。"""
        m = self.machine()
        in_flight = m["ch"] == ch and m["state"] not in ("NEXT", "DONE") and m["version"]
        base = m["version"] if in_flight else self.chapters.current(ch)
        vid = self.chapters.patch(base, patches, actor="author", reason=reason)
        if in_flight:
            self._set(m["state"], version=vid)
            self.db.put(f"decision:{ch}:{vid}", "recheck")
        else:
            await self.refinalize(ch, vid)
        return vid

    async def refinalize(self, ch, vid):
        """已定稿章节换了新版本：设为当前定稿 → 重新抽取 → 重放。影响分析的单向扫描也走这里。"""
        self.chapters.set_current(ch, vid, final=True)
        ex.apply(self, ch, vid, await ex.extract(self, ch, vid))

    def export(self, out: str | Path | None = None, *, fmt: str | None = None,
               split: bool = False, include_draft: bool = False) -> dict:
        """导出小说成书：支持整本单文件或按章分文件，支持 md 与 txt 两种格式。"""
        def safe(name: str) -> str:
            return re.sub(r'[\\/:*?"<>|\r\n]+', "_", (name or "").strip()).strip(" ._") or "novel"

        if fmt is None:
            ext = Path(out).suffix.lower() if (out and not split) else ""
            fmt = ext[1:] if ext in (".md", ".txt") else "md"
        if fmt not in ("md", "txt"):
            raise ValueError(f"不支持的导出格式：{fmt}（可选 md 或 txt）")

        items = [(ch, self.chapters.current(ch), True) for ch in self.chapters.finals()]
        if include_draft:
            done = {ch for ch, _, _ in items}
            for r in self.db.q("SELECT ch, MAX(id) AS vid FROM versions GROUP BY ch ORDER BY ch"):
                if r["ch"] not in done:
                    items.append((r["ch"], r["vid"], False))
            items.sort(key=lambda x: x[0])
        if not items:
            raise ValueError("当前没有可导出的定稿章节（如需包含未定稿草稿请加 --draft）")

        bible = self.plan("bible") or {}
        book_title = (bible.get("title") or self.home.name).strip()
        titles = {c["ch"]: (c.get("title") or "").strip()
                  for c in (self.plan("outline") or {}).get("chapters", [])}

        rendered = []
        total_chars = 0
        for ch, vid, is_final in items:
            ch_title = titles.get(ch, "")
            head = f"第{ch}章 {ch_title}".strip() + ("" if is_final else "（草稿）")
            paras = [p["text"].strip() for p in self.chapters.paragraphs(vid) if p["text"].strip()]
            total_chars += sum(len(p) for p in paras)
            if fmt == "md":
                body = "\n\n".join(paras)
            else:
                body = "\n\n".join(f"\u3000\u3000{p.lstrip()}" for p in paras)
            rendered.append((ch, ch_title, head, body))

        if split:
            target_dir = Path(out) if out else (self.home / "chapters")
            target_dir.mkdir(parents=True, exist_ok=True)
            for ch, ch_title, head, body in rendered:
                suffix_name = f"_{safe(ch_title)}" if ch_title else ""
                fname = f"{ch:03d}{suffix_name}.{fmt}"
                prefix = f"# {head}" if fmt == "md" else head
                (target_dir / fname).write_text(f"{prefix}\n\n{body}\n", encoding="utf-8")
            return {"path": target_dir, "files": len(rendered), "chapters": len(rendered),
                    "chars": total_chars, "format": fmt}

        if out is None:
            target_file = self.home / f"{safe(book_title)}.{fmt}"
        else:
            p = Path(out)
            target_file = (p / f"{safe(book_title)}.{fmt}") if (p.exists() and p.is_dir()) else p
        target_file.parent.mkdir(parents=True, exist_ok=True)
        if fmt == "md":
            blocks = [f"# 《{book_title}》"] + [f"## {head}\n\n{body}" for _, _, head, body in rendered]
            text = "\n\n".join(blocks) + "\n"
        else:
            blocks = [f"《{book_title}》"] + [f"{head}\n\n{body}" for _, _, head, body in rendered]
            text = "\n\n\n".join(blocks) + "\n"
        target_file.write_text(text, encoding="utf-8")
        return {"path": target_file, "files": 1, "chapters": len(rendered), "chars": total_chars, "format": fmt}