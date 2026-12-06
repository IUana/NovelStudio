"""Writer 的 context pack（D10）：由代码按细纲组装，有字符预算，按优先级填充。

为什么不让 Writer 自己去查：模型经常想不起来该查「右手的伤好了没有」，而这正是要解决的问题。
所以关键状态、文风口吻锚点、关联历史细节与远期卷宗摘要全部由代码主动推给它，工具只用来补查。
各段的取舍会记在 sections 里，写进 Writer 的 session 日志，事后能回答「它写这一章时到底看到了什么」。
"""
import hashlib
import json
from dataclasses import dataclass, field

from . import hierarchy as h
from .llmio import ask_json
from .style import format_style_pack
from .scope import view_for
from .text import bigrams

ARC_SIZE = 10

ARC_SYSTEM = """[task:arc_summary]
你是小说档案员。请把下面连续若干章的单章摘要浓缩为一段高密度的「卷宗脉络摘要」（180–280字），
保留主线推进、关键转折、主要人物变故与伏笔去向，供后续章节把握长程来龙去脉。
只输出 JSON：{"summary": "..."}"""

LAYER_SYSTEM = """[task:layer_summary]
你是小说档案员。下面是一卷（或一整部）书按章排列的摘要。请浓缩成一段 300–450 字的「前情提要」，
保留主线走向、关键转折、主要人物的变故与结局状态、仍未收束的悬念，供后面的卷 / 部把握来龙去脉。
只输出 JSON：{"summary": "..."}"""


@dataclass
class Pack:
    text: str
    sections: list[dict] = field(default_factory=list)   # [{"name", "chars", "truncated"}]


def plan_entities(plan: dict) -> list[str]:
    ids = []
    for s in plan.get("scenes", []):
        ids += [s["location"], *s["characters"]]
    return list(dict.fromkeys(ids))


async def ensure_arc_summaries(studio, before_ch: int, *, arc_size: int = ARC_SIZE) -> int:
    """三级记忆之远期层：本卷内每满 10 章已定稿章节，自动归并缓存一段卷宗摘要（arcs 表）。
    只在卷内分块（D40）：以前按章号每 10 章一块，多部时一块会横跨两部；更早的卷和部改用 snapshots 的卷 / 部摘要。"""
    db = studio.db
    done = {(r["start_ch"], r["end_ch"]) for r in db.q("SELECT start_ch, end_ch FROM arcs")}
    vol = h.volume_for_ch(db, before_ch)
    chs = [r["ch"] for r in db.q("SELECT ch FROM chapters WHERE volume_id = ? AND ch < ? ORDER BY ch", vol, before_ch)]
    created = 0
    for i in range(0, len(chs) - arc_size + 1, arc_size):
        start, end = chs[i], chs[i + arc_size - 1]
        if (start, end) in done:
            continue
        rows = db.q("SELECT ch, summary FROM chapters WHERE final = 1 AND volume_id = ? AND ch BETWEEN ? AND ? "
                    "ORDER BY ch", vol, start, end)
        if len(rows) < arc_size:
            continue
        lines = "\n".join(f"第{r['ch']}章：{r['summary'] or '（无摘要）'}" for r in rows)
        res = await ask_json(studio.llm, ARC_SYSTEM, f"请浓缩第 {start}–{end} 章摘要：\n{lines}", purpose="arc_summary")
        summary = (res.get("summary") or "；".join((r["summary"] or "")[:24] for r in rows)).strip()[:400]
        db.x("INSERT OR REPLACE INTO arcs(start_ch, end_ch, summary) VALUES (?,?,?)", start, end, summary)
        created += 1
    return created


def layer_sources(studio, ch: int) -> list[tuple]:
    """写第 ch 章时需要的上层摘要（D40）：[(level, ref_id, 显示名, 下层原文)]，由远及近。
    - 时间轴更早、且本部可以继承内容的部（sequential）：部摘要，原文是那部各章摘要；
    - 本部更早的卷：卷摘要，原文是那卷各章摘要；
    - 本卷：不在这里，用十章卷宗（arcs）+ 近几章摘要。
    episodic 的部 allowed_books 为空，自然拿不到别部的摘要。"""
    db, v = studio.db, view_for(studio.db, ch)
    out = []

    def chapter_lines(where, *args):
        rows = db.q(f"SELECT c.ch, c.summary FROM chapters c JOIN volumes v ON v.id = c.volume_id "
                    f"WHERE c.final = 1 AND {where} ORDER BY v.seq, c.ch", *args)
        return "\n".join(f"第{r['ch']}章：{r['summary'] or '（无摘要）'}" for r in rows)

    for b in sorted(v.allowed_books, key=lambda b: v.timeline.get(b, 0)):
        src = chapter_lines("v.book_id = ?", b)
        if src:
            title = db.one("SELECT title FROM books WHERE id = ?", b)["title"] or b
            out.append(("book", b, f"《{title}》", src))
    cur = db.one("SELECT seq FROM volumes WHERE id = ?", v.volume_id)
    for vol in db.q("SELECT id, title, seq FROM volumes WHERE book_id = ? AND seq < ? ORDER BY seq",
                    v.book_id, cur["seq"] if cur else 0):
        src = chapter_lines("c.volume_id = ?", vol["id"])
        if src:
            out.append(("volume", vol["id"], f"本部第{vol['seq']}卷" + (f"《{vol['title']}》" if vol["title"] else ""), src))
    return out


def _src_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


async def ensure_summaries(studio, ch: int) -> int:
    """写第 ch 章前把需要的摘要都备好：本卷十章卷宗 + 上层的卷 / 部摘要。
    下层变了（修订、改设定导致重抽摘要）src_hash 就对不上，这里重新生成，旧的那条删掉。"""
    created = await ensure_arc_summaries(studio, ch)
    db = studio.db
    for level, ref, title, src in layer_sources(studio, ch):
        digest = _src_hash(src)
        row = db.one("SELECT src_hash FROM snapshots WHERE level = ? AND ref_id = ? ORDER BY id DESC LIMIT 1", level, ref)
        if row and row["src_hash"] == digest:
            continue
        res = await ask_json(studio.llm, LAYER_SYSTEM, f"请浓缩{title}：\n{src}", purpose="layer_summary")
        body = (res.get("summary") or src[:450]).strip()
        with db.tx():
            db.x("DELETE FROM snapshots WHERE level = ? AND ref_id = ?", level, ref)
            db.x("INSERT INTO snapshots(level, ref_id, body, src_hash, created_at, stale) VALUES (?,?,?,?,?,0)",
                 level, ref, body, digest, db.clock())
        created += 1
    return created


def history_lines(studio, ch: int) -> list[str]:
    """前情脉络（由远及近）：更早的部 → 本部更早的卷 → 本卷的十章卷宗。只读，不调模型：
    摘要过期就标 stale 并先用旧的，下次 ensure_summaries 时重新生成。"""
    db, canon = studio.db, studio.canon_for(ch)
    lines = []
    for level, ref, title, src in layer_sources(studio, ch):
        row = db.one("SELECT id, body, src_hash, stale FROM snapshots WHERE level = ? AND ref_id = ? "
                     "ORDER BY id DESC LIMIT 1", level, ref)
        if not row:
            continue
        if row["src_hash"] != _src_hash(src) and not row["stale"]:
            db.x("UPDATE snapshots SET stale = 1 WHERE id = ?", row["id"])
        lines.append(f"- {'前作' if level == 'book' else ''}{title}：{row['body']}")
    lines += [f"- 第{r['start_ch']}–{r['end_ch']}章：{r['summary']}" for r in canon.arcs_before(ch)]
    return lines


def recall_notes(studio, ch: int, plan: dict, *, limit: int = 8) -> list[dict]:
    """三级记忆之细节层：按本章登场实体 + 节拍/线索词面重合度，从前文已定稿 notes 中主动召回高相关伏笔与细节。"""
    canon, db = studio.canon_for(ch), studio.db
    rows = db.q("SELECT n.id, n.ch, n.entity, n.text, n.quote FROM notes n "
                "JOIN chapters c ON c.ch = n.ch AND c.current = n.version "
                "WHERE c.final = 1 AND n.ch != ? ORDER BY n.id DESC", ch)
    # 不按章号预过滤：后写的前传章号更大，却在故事上「已发生」。先后只看视图和 seq（D36）
    seq = canon.seq_fn()
    rows = sorted((r for r in rows if canon.past_ch(r["ch"], ch - 1) and (not r["entity"] or canon.entity(r["entity"]))),
                  key=lambda r: seq(r["ch"]), reverse=True)
    if not rows:
        return []
    beat_blob = " ".join(b.get("text", "") for b in plan.get("beats", []))
    active_ids = set(plan_entities(plan)) | set(canon.mentioned(beat_blob))
    thread_ids = {t["thread"] for b in plan.get("beats", []) for t in b.get("threads", [])}
    t_titles = [r["title"] for r in canon.threads() if r["id"] in thread_ids]
    due_titles = [d["title"] for d in canon.threads_due(ch)]
    query_bg = bigrams(" ".join([beat_blob, *t_titles, *due_titles]))
    active_names = [n for eid in active_ids for n in canon.names(eid) if len(n) >= 2]

    scored = []
    seen_text = set()
    for r in rows:
        txt = (r["text"] or "").strip()
        if not txt or txt in seen_text:
            continue
        score = 0.0
        if r["entity"] in active_ids:
            score += 4.0
        blob = f"{txt} {r['quote'] or ''}"
        if any(name in blob for name in active_names):
            score += 2.0
        if query_bg:
            score += len(bigrams(blob) & query_bg) * 1.5
        if score >= 2.0:
            seen_text.add(txt)
            scored.append((score + min(0.5, r["ch"] / max(1, ch) * 0.5), dict(r)))
    scored.sort(key=lambda x: (-x[0], -x[1]["ch"]))
    picked = [item for _, item in scored[:limit]]
    picked.sort(key=lambda x: (x["ch"], x["id"]))
    return picked


def build_pack(studio, ch: int, budget: int = 10_000) -> Pack:
    canon, db = studio.canon_for(ch), studio.db
    plan = json.loads(db.one("SELECT body FROM plans WHERE kind = 'ch_plan' AND ch = ?", ch)["body"])
    ids = plan_entities(plan)
    sections = []

    # 1. 本章细纲：最重要，永远放第一
    lines = [f"本章故事时间：第 {plan['story_day']} 天"]
    for s in plan["scenes"]:
        who = "、".join(canon.label(c) for c in s["characters"])
        lines.append(f"场景 {s['id']}：{canon.label(s['location'])}；在场：{who}")
    for b in plan["beats"]:
        th = "".join(f"〔线索 {t['thread']}·{t['kind']}〕" for t in b.get("threads", []))
        lines.append(f"- {b['id']}（{b['scene']}）{b['text']}{th}")
    sections.append(("本章细纲", "\n".join(lines)))

    # 2. 登场实体在上一章末的状态：一致性的关键输入
    facts = [f for i in ids for f in canon.state_after(ch - 1, i)]
    sections.append(("登场实体当前状态（必须遵守，除非本章正文明确写出变化）",
                     "\n".join(f"- #{f['id']} {canon.describe(f, ch)}" for f in facts) or "（无）"))

    # 3. 世界规则：境界表 + 其他规则
    realms = " < ".join(canon.realms())
    other = [f"- {r['key']}：{r['value']}" for r in canon.rules() if r["kind"] != "realm"]
    rule_lines = ([f"境界从低到高：{realms}"] if realms else []) + other
    sections.append(("世界规则", "\n".join(rule_lines) or "（无特殊等级限制）"))

    # 4. 到期线索
    due = canon.threads_due(ch)
    todo = {"plant": "本章应埋设", "resolve": "本章应回收", "approach": "即将回收，可做铺垫"}
    sections.append(("线索提醒", "\n".join(f"- {t['id']}「{t['title']}」：{todo[t['todo']]}（计划第{t['payoff_ch']}章回收）"
                                         for t in due) or "（无）"))

    # 5. 写作风格与口吻锚点（导入残稿、挂载全局文风卡或动态向量召回片段时生效）
    style_block = format_style_pack(studio, plan, ch=ch)
    if style_block:
        sections.append(("写作风格与口吻锚点", style_block))

    # 6. 近 3 章摘要
    rows = canon.final_summaries(ch, 3)
    sections.append(("近几章摘要", "\n".join(f"第{r['ch']}章：{r['summary']}" for r in reversed(rows)) or "（这是第一章）"))

    # 7. 上一章结尾原文：衔接语气和场面
    prev_ch = canon.prev_ch(ch)          # 故事顺序上的上一章，不一定是 ch - 1（D36）
    if prev_ch and canon.view is not None and canon.view.book_of.get(prev_ch) != canon.view.book_id:
        # 一部的开头不贴前一部的结尾原文：原文里会带着没引入的别部配角，衔接交给「前情卷宗脉络」里的部摘要（D43）
        prev_ch = None
    prev = studio.chapters.current(prev_ch) if prev_ch else None
    tail = studio.chapters.text(prev)[-600:] if prev else ""
    sections.append(("上一章结尾", tail or "（无）"))

    # 8. 主动召回的历史细节与备注（跨章呼应道具、暗伤、约定等非槽位细节）
    recalled = recall_notes(studio, ch, plan)
    if recalled:
        note_lines = [
            f"- [第{n['ch']}章·{canon.label(n['entity'])}] {n['text']}"
            + (f"（原句：「{n['quote'][:45]}」）" if n.get("quote") else "")
            for n in recalled
        ]
        sections.append(("关联前文细节与备注", "\n".join(note_lines)))

    # 9. 前情脉络：更早的部 / 卷用分层摘要，本卷用十章卷宗（D40）。上下文随部数增长的只有这几行
    history = history_lines(studio, ch)
    if history:
        sections.append(("前情卷宗脉络", "\n".join(history)))

    out, report, left = [], [], budget
    scrub = canon.scrubber()
    for name, body in sections:
        block = f"## {name}\n{scrub(body)}"   # 摘要、卷宗、原文里点名的视图外人物换成「某人」（D43）
        if left <= len(name) + 10:
            report.append({"name": name, "chars": 0, "truncated": True})
            continue
        truncated = len(block) > left
        block = block[:left]
        out.append(block)
        left -= len(block)
        report.append({"name": name, "chars": len(block), "truncated": truncated})
    return Pack("\n\n".join(out), report)
