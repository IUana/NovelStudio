"""前端 Live 模式的唯一数据来源：整本书的状态一次读出来，形状对齐前端的 `ZhushuangDataset`。

为什么做成一个汇总接口而不是让前端拼五六个：一次读取前后一致（不会章节列表是新的、事实还是旧的），
映射层也薄。章节正文不在这里，按版本另取（`/api/versions/{vid}`），否则一次要搬全书所有版本。

这里是作者视角（不过滤的 canon），面板上「看第 N 章时的状态」由前端按 `seq` 筛：
每条事实带 `from_seq / to_seq`，每章带 `seq`。前后一律比 seq，不比章号——前传写在后面时章号更大，
故事上却更早（D36）。
"""
import json

from . import gates
from . import hierarchy as h


# 整部级审批点：不属于某一章（见 book_approvals）
BOOK_GATES = ("bible", "outline", "onboard")


def _rows(rs) -> list[dict]:
    return [dict(r) for r in rs]


def book_approvals(studio) -> list[dict]:
    """设定集 / 粗纲 / 接管的留痕。approvals 记的 ch 是放行时状态机的章号：第一部的设定集和粗纲是 0，
    新开一部的粗纲是上一部最后一章（first_ch - 1），接管是已导入的章数 K——都不是「这一章的审批」，
    所以不进章节留痕，按部归类：粗纲归 first_ch = ch + 1 的那一部，设定集和接管归第一部。"""
    db = studio.db
    starts: dict[int, str] = {}
    for b in db.q("SELECT id FROM books ORDER BY seq"):
        starts.setdefault(studio.book_range(b["id"])[0], b["id"])
    first = db.one("SELECT id FROM books ORDER BY seq LIMIT 1")
    first_id = first["id"] if first else None
    out = []
    for a in db.q("SELECT gate, ch, version, by, preset, note, ts FROM approvals "
                  f"WHERE ch IS NULL OR ch = 0 OR gate IN {BOOK_GATES} ORDER BY id"):
        bid = starts.get((a["ch"] or 0) + 1, first_id) if a["gate"] == "outline" else first_id
        out.append({**dict(a), "book_id": bid})
    return out


def chapter_list(studio) -> list[dict]:
    """目录：粗纲里规划的章 + 已经有行的章（并集），带各自的写作进度、细纲、版本和所属部 / 卷。"""
    db = studio.db
    outline = {c["ch"]: c for c in (studio.plan("outline") or {}).get("chapters", [])}
    written = {r["ch"]: dict(r) for r in db.q(
        "SELECT c.*, (SELECT COUNT(*) FROM issues i WHERE i.version = c.current AND i.status = 'open'"
        " AND i.action != 'none') AS open_issues FROM chapters c WHERE c.ch > 0 ORDER BY ch")}
    plans = {r["ch"]: r for r in db.q("SELECT ch, body, approved FROM plans WHERE kind = 'ch_plan'")}
    versions: dict[int, list] = {}
    for v in db.q("SELECT id, ch, parent, actor, reason, created_at FROM versions ORDER BY id"):
        versions.setdefault(v["ch"], []).append(dict(v))
    trail: dict[int, list] = {}
    for a in db.q("SELECT gate, ch, version, by, preset, note, ts FROM approvals "
                  f"WHERE ch > 0 AND gate NOT IN {BOOK_GATES} ORDER BY id"):
        trail.setdefault(a["ch"], []).append(dict(a))
    seq = h.story_seq(db)
    total = max([studio.n, *outline.keys(), *written.keys()]) if (outline or written) else studio.n
    out = []
    for ch in range(1, total + 1):
        meta = outline.get(ch, {})
        w = written.get(ch, {"ch": ch, "current": None, "final": 0, "story_day": None,
                             "summary": None, "open_issues": 0})
        plan = plans.get(ch)
        vol = h.volume_for_ch(db, ch)
        out.append({**w, "final": bool(w["final"]), "title": meta.get("title", ""), "act": meta.get("act", ""),
                    "outline_summary": meta.get("summary", ""),
                    "plan": json.loads(plan["body"]) if plan else None,
                    "plan_approved": bool(plan["approved"]) if plan else False,
                    "context_pack": [],   # 每个版本自己的 pack 在 /api/versions/{vid} 里
                    "versions": versions.get(ch, []),
                    "seq": seq(ch), "volume_id": vol, "book_id": h.book_for_ch(db, ch),
                    # 自动放行过的审批点（D34）：目录里标「自动定稿」，作者可以补审
                    "auto_gates": gates.auto_gates(db, ch, w["current"]) if w["current"] else [],
                    "approvals": trail.get(ch, [])})   # 这一章每次离开审批点的留痕（含补审），按时间先后
    return out


def book_list(studio) -> list[dict]:
    db = studio.db
    active = h.active_book(db)
    out = []
    for b in db.q("SELECT * FROM books ORDER BY timeline_order"):
        first, last = studio.book_range(b["id"])
        # 新开一部时 Architect 产出的本部粗纲附加信息（D37、D42）：引入的别部配角、本部新登记的线索，
        # 在 AWAIT_OUTLINE 和粗纲一起审批；第一部没有这份
        row = db.one("SELECT body, approved FROM plans WHERE kind = ? AND ch = 0", f"book_outline:{b['id']}")
        bo = json.loads(row["body"]) if row else None
        out.append({**dict(b), "first_ch": first, "last_ch": last, "active": b["id"] == active,
                    "brief": db.get(f"book_brief:{b['id']}") or "",
                    "outline": {"cast_import": bo.get("cast_import") or [],
                                "threads": [{"id": t.get("id"), "title": t.get("title"), "scope": t.get("scope", "book")}
                                            for t in bo.get("threads") or []],
                                "approved": bool(row["approved"])} if bo else None,
                    "volumes": _rows(db.q("SELECT * FROM volumes WHERE book_id = ? ORDER BY seq", b["id"])),
                    "cast": sorted(h.cast_of(db, b["id"])),
                    "open_threads": studio.canon.open_book_threads(b["id"])})
    return out


def _plan(studio, kind) -> tuple[dict | None, bool]:
    row = studio.db.one("SELECT body, approved FROM plans WHERE kind = ? AND ch = 0", kind)
    return (json.loads(row["body"]), bool(row["approved"])) if row else (None, False)


def snapshot(studio) -> dict:
    db, canon = studio.db, studio.canon
    seq = h.story_seq(db)
    bible, bible_ok = _plan(studio, "bible")
    outline, outline_ok = _plan(studio, "outline")
    style, style_ok = _plan(studio, "style")
    chapters = chapter_list(studio)

    # 参与重放的增量（含作废的，面板上要能看到「被作废了」）：不挂版本的，或挂在当前定稿版本上的
    deltas = _rows(db.q("SELECT d.* FROM deltas d LEFT JOIN chapters c ON c.ch = d.ch "
                        "WHERE d.version IS NULL OR (d.version = c.current AND c.final = 1) ORDER BY d.id"))
    by_id = {d["id"]: d for d in deltas}
    facts = []
    for f in db.q("SELECT * FROM facts ORDER BY id"):
        d = by_id.get(f["id"])
        facts.append({**dict(f), "text": canon.describe(f), "quote": d["quote"] if d else None,
                      "pid": d["pid"] if d else None, "source_ch": d["ch"] if d else f["from_ch"],
                      "source": d["source"] if d else None,
                      "from_seq": seq(f["from_ch"]), "to_seq": seq(f["to_ch"]) if f["to_ch"] is not None else None})

    thread_events = sorted(_rows(db.q(
        "SELECT e.* FROM thread_events e JOIN chapters c ON c.ch = e.ch AND c.current = e.version "
        "WHERE c.final = 1 ORDER BY e.id")), key=lambda e: seq(e["ch"]))
    notes = sorted(_rows(db.q(
        "SELECT n.* FROM notes n JOIN chapters c ON c.ch = n.ch AND c.current = n.version "
        "WHERE c.final = 1 ORDER BY n.id")), key=lambda n: seq(n["ch"]))

    return {
        "book_title": (bible or {}).get("title") or studio.home.name,
        "n_chapters": studio.n,
        "machine": dict(studio.machine()),
        "preset": studio.gate_policy()["preset"],
        "gates": studio.gate_policy()["gates"],   # 前端按策略表说明「放行后会跑到哪」，不按预设名猜
        # 整部级审批点（设定集 / 粗纲 / 接管）的留痕，带所属的部
        "book_approvals": book_approvals(studio),
        "gate_mode": "auto" if studio.is_auto() else "gated",
        "paused": bool(db.get("paused")),
        # 导入残稿 / 提纲后的接管信息（AWAIT_ONBOARD 审阅页用）；不是导入的工程为 None
        "onboard": ({**onboard, "approved": bool(db.get("onboard_approved"))}
                    if (onboard := db.get("onboard")) else None),
        "telemetry": {"spent_chars": studio.llm.spent(),
                      "llm_calls": db.one("SELECT COUNT(*) AS n FROM llm_calls")["n"],
                      "sessions": db.one("SELECT COUNT(*) AS n FROM sessions")["n"]},
        "bible": bible, "outline": outline, "style": style,
        "approved": {"bible": bible_ok, "outline": outline_ok, "style": style_ok},
        "entities": [{**dict(r), "aliases": json.loads(r["aliases"] or "[]")}
                     for r in db.q("SELECT * FROM entities ORDER BY kind, tier, id")],
        "world_rules": _rows(db.q("SELECT * FROM world_rules ORDER BY kind, rank, key")),
        "threads": list(canon.thread_status(10 ** 9).values()),
        "thread_events": thread_events,
        "deltas": deltas,
        "facts": facts,
        "notes": notes,
        "chapters": chapters,
        "chapter_versions": {str(c["ch"]): c["versions"] for c in chapters if c["versions"]},
        "seq": {str(c["ch"]): c["seq"] for c in chapters},
        "books": book_list(studio),
        "arcs": _rows(db.q("SELECT * FROM arcs ORDER BY start_ch")),
    }
