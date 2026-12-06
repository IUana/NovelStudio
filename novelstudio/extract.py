"""canon 抽取：定稿正文 → 状态增量 + 备注 + 线索事件 + 新实体/别名提议 + 摘要 + 故事时间。

两条防线（D9）：
1. 每条增量都必须附原文引句，代码校验它确实是本章的子串，并定位到 pid——挡幻觉。
2. 实体必须引用已登记的 id，或者引用同一次输出里提议的新实体——挡「林寒 / 林师兄」分裂成两个人。
不合格的条目不会入库，而是进 rejected，计数写进日志；拒收率本身就是一个要盯的指标。

同一个函数也用于草稿：检测阶段对草稿跑一遍抽取，规则检测拿它和 canon 比对，但结果不入库（不变量 3）。
结果按 version 缓存：草稿检测时抽过一次，定稿时版本没变就直接复用，省一次调用。
"""
import json

from .architect import check_slot
from .canon import ID_RE, KINDS, SLOTS
from .kernel.tools import ToolError
from .llmio import ask_json
from .text import contains

EXTRACT_SYSTEM = """[task:extract]
你是小说的 canon 抽取器：从一章正文里找出「状态发生了变化」的事实，输出 JSON。
槽位只能用：{slots}。其中 伤势/持有物/关系/已知信息 必须带 key（部位 / 物品 id / 对方 id / 秘密的简短名）。
op=set 表示状态变为 value；op=end 表示这个状态结束（伤好了、东西丢了、关系破裂）。
规则：
- 只记本章正文里明确写出的变化，不要推测；每条必须附一句原文引句 quote（逐字摘抄，至少 6 个字）。
- entity 必须用下面实体表里的 id。正文里出现了实体表里没有、且之后可能重要的角色/地点/物品时，
  写进 new_entities（自拟 id），正文里出现已有实体的新称呼时写进 new_aliases。
- 位置的 value 用地点 id；境界的 value 用境界表里的名字（可带层数）。
- 不属于槽位、但以后可能用得上的细节写进 notes（一句话 + 引句）。
- threads 只针对线索表里的线索，记录本章对它的动作：「未埋设」的线索首次在正文落地只能填 plant；
  「已埋设」的线索在本章有新进展或呼应填 advance；悬念揭晓闭合填 resolve。
- story_day 是本章结束时的故事内天数；summary 是 100 字以内的本章摘要。
输出格式：
{{"deltas":[{{"entity","slot","key","op","value","days","quote"}}],"notes":[{{"entity","text","quote"}}],
 "threads":[{{"thread","kind","quote"}}],"new_entities":[{{"id","kind","name","quote"}}],
 "new_aliases":[{{"entity","alias","quote"}}],"story_day":0,"summary":""}}"""


def _prompt(studio, ch, vid) -> str:
    canon, chapters = studio.canon_for(ch), studio.chapters
    text = chapters.text(vid)
    ents = [f"- {e['id']}（{e['kind']}）{e['name']}" + (f"，别名：{'、'.join(json.loads(e['aliases']))}"
                                                        if json.loads(e["aliases"]) else "")
            for e in canon.entities()]
    present = canon.mentioned(text)
    state = [f"- {canon.describe(f)}" for i in present for f in canon.state_after(ch - 1, i)]
    threads = []
    for s in canon.thread_status(ch - 1).values():
        if s["resolved"] is not None:
            continue
        st = (f"未埋设，计划第{s['plant_ch']}章埋设、第{s['payoff_ch']}章回收" if s["planted"] is None
              else f"第{s['planted']}章已埋设，计划第{s['payoff_ch']}章回收")
        threads.append(f"- {s['id']}：{s['title']}〔{st}〕")
    return "\n\n".join([
        f"第 {ch} 章。上一章结束时的故事天数：{canon.story_day(ch - 1)}",
        "## 实体表\n" + "\n".join(ents),
        "## 境界表\n" + " < ".join(canon.realms()),
        "## 登场实体在本章开始前的状态（只记变化）\n" + ("\n".join(state) or "（无）"),
        "## 线索表\n" + ("\n".join(threads) or "（无）"),
        "## 正文\n" + text,
    ])


def validate(studio, ch, vid, raw: dict) -> dict:
    canon, chapters = studio.canon_for(ch), studio.chapters
    text = chapters.text(vid)
    out = {"deltas": [], "notes": [], "threads": [], "new_entities": [], "new_aliases": [], "rejected": [],
           "story_day": raw.get("story_day"), "summary": (raw.get("summary") or "")[:300]}

    def reject(kind, item, why):
        out["rejected"].append({"kind": kind, "item": item, "why": why})

    def quoted(item):
        q = item.get("quote") or ""
        return chapters.locate(vid, q) if contains(text, q, 6) else None

    proposed = set()
    for e in raw.get("new_entities", []):
        eid = e.get("id", "")
        if not ID_RE.match(eid) or canon.entity_any(eid) or e.get("kind") not in KINDS:
            reject("new_entity", e, "id 不合规范、已存在，或 kind 不合法")
        elif not contains(text, e.get("name", ""), 2):
            reject("new_entity", e, "名字没有出现在正文里")
        else:
            proposed.add(eid)
            out["new_entities"].append(e)
    for a in raw.get("new_aliases", []):
        if not canon.entity(a.get("entity")) or not contains(text, a.get("alias", ""), 2):
            reject("new_alias", a, "实体不存在或别名没有出现在正文里")
        else:
            out["new_aliases"].append(a)

    realms = canon.realms()
    for d in raw.get("deltas", []):
        pid = quoted(d)
        if not pid:
            reject("delta", d, "引句不是本章原文（或太短）")
        elif not (canon.entity(d.get("entity")) or d.get("entity") in proposed):
            reject("delta", d, f"未登记的实体 {d.get('entity')}")
        elif d.get("op") not in ("set", "end") or (d["op"] == "set" and not d.get("value")):
            reject("delta", d, "op 必须是 set/end，set 必须有 value")
        else:
            slot, key = (d.get("slot") or "").strip(), (d.get("key") or "").strip()
            if "[" in slot and slot.endswith("]") and not key:
                slot, key = slot[:-1].split("[", 1)
            try:
                is_set = d["op"] == "set"  # end 不带 value，只校验槽位和 key
                check_slot(slot, key, d.get("value") if is_set else None, realms if is_set else [])
            except ToolError as e:
                reject("delta", d, str(e))
                continue
            if slot == "位置" and d["op"] == "set" and not canon.entity(d["value"]) and d["value"] not in proposed:
                reject("delta", d, "位置的 value 必须是地点 id")
                continue
            out["deltas"].append({**d, "slot": slot, "key": key, "pid": pid})
    for n in raw.get("notes", []):
        pid = quoted(n)
        if pid and (canon.entity(n.get("entity")) or n.get("entity") in proposed):
            out["notes"].append({**n, "pid": pid})
        else:
            reject("note", n, "引句或实体不合法")
    t_state = canon.thread_status(ch - 1)
    planted = {tid for tid, s in t_state.items() if s["planted"] is not None}
    for t in raw.get("threads", []):
        tid, kind = t.get("thread"), t.get("kind")
        s = t_state.get(tid)
        if s and s["resolved"] is None and kind in ("plant", "advance", "resolve") and quoted(t):
            if kind == "advance" and tid not in planted:
                kind = "plant"
            elif kind == "plant" and tid in planted:
                kind = "advance"
            if kind in ("plant", "resolve"):
                planted.add(tid)
            out["threads"].append({**t, "kind": kind})
        else:
            reject("thread", t, "线索不存在、已回收、kind 不合法或引句不对")
    return out


async def extract(studio, ch, vid) -> dict:
    cached = studio.db.get(f"extraction:{vid}")
    if cached is not None:
        return cached
    raw = await ask_json(studio.llm, EXTRACT_SYSTEM.format(slots="、".join(SLOTS)), _prompt(studio, ch, vid),
                         purpose="extract")
    result = validate(studio, ch, vid, raw)
    studio.db.put(f"extraction:{vid}", result)
    studio.db.log("extract", ch=ch, version=vid, accepted=len(result["deltas"]), rejected=len(result["rejected"]))
    return result


def apply(studio, ch, vid, result: dict):
    """幂等：先删掉这个版本以前写入的抽取结果再写，崩溃后重跑同一步不会重复入库。
    作者在回灌时取消勾选的增量（rejected_by=human，D35）不删：它们是抽取 P/R 的人工标注；
    重抽本章再抽出同样内容时直接丢弃，不让同一个误报每次重抽都回来。"""
    canon, db = studio.canon_for(ch), studio.db
    with db.tx():
        db.x("DELETE FROM deltas WHERE version = ? AND source = 'extract' AND rejected_by IS NULL", vid)
        db.x("DELETE FROM notes WHERE version = ?", vid)
        db.x("DELETE FROM thread_events WHERE version = ?", vid)
        for e in result["new_entities"]:
            if not canon.entity_any(e["id"]):   # 新实体默认只属于本部；跨部共享需显式晋升为 core
                canon.add_entity(e["id"], e["kind"], e["name"], tier="minor", first_ch=ch, status="proposed",
                                 scope="book", owner_id=canon.view.book_id)
        for a in result["new_aliases"]:
            canon.add_alias(a["entity"], a["alias"])
        for d in result["deltas"]:
            canon.add_delta(ch, d["entity"], d["slot"], d["op"], d.get("value"), d["key"], version=vid,
                            quote=d["quote"], pid=d["pid"], source="extract", days=d.get("days"))
        db.x("DELETE FROM deltas WHERE version = ? AND source = 'extract' AND rejected_by IS NULL AND EXISTS ("
             "SELECT 1 FROM deltas r WHERE r.ch = deltas.ch AND r.rejected_by = 'human' AND r.entity = deltas.entity "
             "AND r.slot = deltas.slot AND r.key = deltas.key AND r.op = deltas.op AND r.value IS deltas.value)", vid)
        for n in result["notes"]:
            db.x("INSERT INTO notes(ch, version, entity, text, quote) VALUES (?,?,?,?,?)",
                 ch, vid, n["entity"], n["text"], n["quote"])
        for t in result["threads"]:
            db.x("INSERT INTO thread_events(thread, ch, version, kind, quote) VALUES (?,?,?,?,?)",
                 t["thread"], ch, vid, t["kind"], t["quote"])
        prev_day = canon.story_day(ch - 1) or 0
        day = result["story_day"] if isinstance(result["story_day"], int) else prev_day
        db.x("UPDATE chapters SET story_day = ?, summary = ? WHERE ch = ?", max(day, prev_day), result["summary"], ch)
        canon.replay()