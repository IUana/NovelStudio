"""Editor：分诊与协商重出方案 agent（D16）。检测器负责「找」，Editor 负责「判」与「按作者意见重拟方案」：

- 去重合并（规则和约束扫描常常报同一件事）
- 用只读工具核实可疑的候选（看原文出处、查事实的来龙去脉），确认是误报的就 drop 并写明理由
- 定严重度和处理方式：patch（段落级修改）/ rewrite（结构性问题，整章重写）/ human（涉及设定调整或剧情二选一，需作者拍板）
- 给出唯一清晰的默认可执行方案：既可改正文（显式列出涉及的全部 target_pids），也可补/改 Canon 设定（canon_ops），
  若有备选方向则单独写进 alt，保证作者选「同意当前方案」时永远无歧义可执行
- 当作者在审阅向导里提出修改意见时，REPROPOSE 角色结合意见与原文重出一版结构化方案供作者确认
"""
import json
import re
from dataclasses import asdict

from .architect import check_slot
from .canon import ID_RE
from .kernel.tools import ToolError
from .workers import Role, arr, obj, run_worker

PID_RE = re.compile(r"\bp\d{3}-\d{3}\b")
# canon.describe 把事实渲染成「值（第N章起，至今约…）」给模型看，Editor 写 canon_ops 时会照抄这个标注，
# 结果进了事实值，之后每次渲染都重复一遍（真模型实测踩到）。章号由 op 的 ch 字段表达，值里一律剥掉
FACT_META_RE = re.compile(r"\s*[（(]\s*第\s*\d+\s*章起[^（）()]*[）)]\s*$")


def strip_fact_meta(val: str) -> str:
    while True:
        out = FACT_META_RE.sub("", val)
        if out == val:
            return out.rstrip("；;，, ")
        val = out

CANON_OP_SCHEMA = obj(
    ["op"],
    op={"enum": ["set", "end", "void", "thread"]},
    ch="integer", entity="string", slot="string", key="string", value="string",
    delta_id="integer", id="string", title="string", plant_ch="integer", payoff_ch="integer",
)

SYSTEM = """你是小说编辑（Editor）。输入是检测流水线给出的候选问题（每条有编号、引句和证据事实编号）、实体/境界表和本章正文。
你要做分诊：
- 可以用 get_fact / lookup_entity / read_paragraph 核实证据；确认是误报的，放进一个 action=drop 的条目并写明理由。
- 同一件事的多条候选合并成一个 issue（from 里列出所有候选编号）。
- action：patch = 改几段就能解决；rewrite = 结构性问题，需整章重写；human = 涉及补/改设定或剧情分歧，需作者拍板后执行。
- 无论 action 是什么（除 drop 外），proposal 都只写【唯一推荐的默认执行方案】，message 简述诊断原因：
  - edit_mode 标明默认方案对正文的处理：patch（改指定段落，必须在 target_pids 列出方案涉及的全部段落编号）、
    rewrite（整章重写）、none（正文一字不改，仅靠补/改设定或放行解决）。
  - canon_ops 只在 action=human 需要补登/结束【本章之前（第 0 至上一章）】的设定或登记伏笔时填写；
    action=patch/rewrite 只改本章正文，本章内发生的状态变化定稿后会自动抽取，canon_ops 必须留空 []。
  - 若存在另一种可选改法（如「不补设定而改为弱化台词」），简明写进 alt 供作者参考，不要混在 proposal 里写成二选一。
每个候选编号必须恰好出现在一个条目的 from 里。用 submit_triage 提交。"""

REPROPOSE_SYSTEM = """你是小说编辑（Editor）。作者正在审阅本章的一条问题，并针对原方案提出了自然语言修改意见。
请用只读工具核实正文或设定（如需），把作者的意图整理成一份【唯一、具体、可直接执行的新修改方案】：
- edit_mode：patch（改局部段落，target_pids 必须列出本次要改动的全部段落 pid）/ rewrite（整章重写）/ none（正文保留不改）。
- proposal：写清具体改法（改哪几段、怎么改；若 edit_mode=none 则说明保留原文及设定处理方式），Writer 会直接照着改。
- canon_ops：若新方案需要补登事实（op=set）、结束旧状态（op=end）、作废旧增量（op=void）或登记伏笔（op=thread），准确填好结构化字段；不需要就传空数组 []。
用 submit_plan 提交。"""

SCHEMA = obj(["issues"], issues=arr(obj(["from", "action"], **{
    "from": arr("string"),
    "action": {"enum": ["patch", "rewrite", "human", "drop"]},
    "edit_mode": {"enum": ["patch", "rewrite", "none"]},
    "severity": {"enum": ["low", "medium", "high"]},
    "message": "string",
    "proposal": "string",
    "alt": "string",
    "target_pids": arr("string"),
    "canon_ops": arr(CANON_OP_SCHEMA),
})))

PLAN_SCHEMA = obj(
    ["edit_mode", "proposal"],
    edit_mode={"enum": ["patch", "rewrite", "none"]},
    proposal="string",
    target_pids=arr("string"),
    canon_ops=arr(CANON_OP_SCHEMA),
)


def _entities_brief(studio, ch: int) -> list[dict]:
    return [{"id": e["id"], "kind": e["kind"], "name": e["name"]} for e in studio.canon_for(ch).entities()]


def validate_canon_ops(ops: list[dict], studio, ch: int) -> list[dict]:
    canon = studio.canon_for(ch)
    realms = canon.realms()
    clean = []
    for idx, raw in enumerate(ops or []):
        op = raw.get("op")
        if op in ("set", "end"):
            eid = canon.resolve(raw.get("entity", ""))
            if not eid:
                raise ToolError(f"canon_ops[{idx}] 的实体「{raw.get('entity')}」不存在，请使用实体表里的 id")
            slot, key = (raw.get("slot") or "").strip(), (raw.get("key") or "").strip()
            if "[" in slot and slot.endswith("]") and not key:
                slot, key = slot[:-1].split("[", 1)
            val = raw.get("value") if op == "set" else None
            if op == "set" and isinstance(val, str):
                val = strip_fact_meta(val)
            if op == "set" and not val:
                raise ToolError(f"canon_ops[{idx}] op=set 必须提供 value")
            check_slot(slot, key, val, realms if op == "set" else [])
            if slot == "位置" and op == "set":
                loc = canon.resolve(val)
                if not loc:
                    raise ToolError(f"canon_ops[{idx}] 位置的 value「{val}」必须是已登记的地点 id")
                val = loc
            default_ch = 0 if op == "set" else max(0, ch - 1)
            tch = int(raw["ch"]) if raw.get("ch") is not None else default_ch
            max_ch = max(0, ch - 1)
            if not (0 <= tch <= max_ch):
                raise ToolError(f"canon_ops[{idx}] 只用于补/改本章之前（第 0–{max_ch} 章）的设定；"
                                f"第 {ch} 章自身的状态变化写在正文里即可，不要填进 canon_ops")
            clean.append({"op": op, "ch": tch, "entity": eid, "slot": slot, "key": key, "value": val})
        elif op == "void":
            did = raw.get("delta_id")
            if not isinstance(did, int) or not canon.delta(did):
                raise ToolError(f"canon_ops[{idx}] op=void 需要合法的 delta_id（事实编号）")
            clean.append({"op": "void", "delta_id": did})
        elif op == "thread":
            tid = raw.get("id") or f"th_rev_{ch}_{idx + 1}"
            if not ID_RE.match(tid):
                raise ToolError(f"canon_ops[{idx}] 线索 id「{tid}」不合规范")
            title = (raw.get("title") or "").strip()
            if not title:
                raise ToolError(f"canon_ops[{idx}] op=thread 必须填写 title")
            pch = int(raw.get("plant_ch") or ch)
            pay = int(raw.get("payoff_ch") or studio.n)
            if not (1 <= pch <= pay <= studio.n):
                raise ToolError(f"canon_ops[{idx}] 线索章节需要满足 1 ≤ plant_ch({pch}) ≤ payoff_ch({pay}) ≤ {studio.n}")
            clean.append({"op": "thread", "id": tid, "title": title, "plant_ch": pch, "payoff_ch": pay})
        else:
            raise ToolError(f"未知的 canon_ops 类型：{op}")
    return clean


def describe_canon_op(studio, op: dict) -> str:
    canon = studio.canon
    kind = op["op"]
    if kind == "set":
        slot = f"{op['slot']}[{canon.label(op['key']) if op['key'] else ''}]" if op.get("key") else op["slot"]
        val = canon.label(op["value"]) if op["slot"] == "位置" else op["value"]
        return f"补登设定（第 {op['ch']} 章起）：{canon.label(op['entity'])} · {slot} = {val}"
    if kind == "end":
        slot = f"{op['slot']}[{canon.label(op['key']) if op['key'] else ''}]" if op.get("key") else op["slot"]
        return f"结束旧状态（第 {op['ch']} 章起）：{canon.label(op['entity'])} · {slot}"
    if kind == "void":
        d = canon.delta(op["delta_id"])
        detail = f"第 {d['ch']} 章 {canon.label(d['entity'])}·{d['slot']}={d['value']}" if d else ""
        return f"作废旧记录：#{op['delta_id']} {detail}".strip()
    if kind == "thread":
        return f"登记伏笔线索：{op['id']}「{op['title']}」（第 {op['plant_ch']} 章埋 → 第 {op['payoff_ch']} 章收）"
    return json.dumps(op, ensure_ascii=False)


def extract_mentioned_pids(text: str, valid_pids: set[str]) -> list[str]:
    return [p for p in dict.fromkeys(PID_RE.findall(text or "")) if p in valid_pids]


def make_validate_triage(studio, ch: int, valid_pids: set[str]):
    def validate(out, task):
        ids = [c["id"] for c in task["candidates"]]
        seen = [i for it in out["issues"] for i in it["from"]]
        unknown = set(seen) - set(ids)
        if unknown:
            raise ToolError(f"不存在的候选编号：{sorted(unknown)}")
        missing = [i for i in ids if i not in seen]
        dup = {i for i in seen if seen.count(i) > 1}
        if missing or dup:
            raise ToolError(f"每个候选必须恰好处理一次。漏掉：{missing}；重复：{sorted(dup)}")
        for it in out["issues"]:
            if it["action"] == "drop":
                if not (it.get("message") or "").strip():
                    raise ToolError("action=drop 时必须在 message 写明误报理由")
                continue
            if not (it.get("proposal") or "").strip():
                raise ToolError("除 drop 外，每个 issue 都要写 proposal")
            if it.get("canon_ops") and it["action"] != "human":
                raise ToolError("带有 canon_ops（修改前文/设定）的条目必须设 action='human' 交作者确认；"
                                "若只需改本章正文，请把 canon_ops 设为空数组 []")
            bad_pids = set(it.get("target_pids") or []) - valid_pids
            if bad_pids:
                raise ToolError(f"target_pids 里有本章不存在的段落编号：{sorted(bad_pids)}")
            it["_clean_ops"] = validate_canon_ops(it.get("canon_ops") or [], studio, ch)
    return validate


def triage_role(studio, ch: int, valid_pids: set[str]) -> Role:
    return Role("editor", SYSTEM, "submit_triage", SCHEMA, make_validate_triage(studio, ch, valid_pids),
                tools=("get_fact", "lookup_entity", "read_paragraph"), max_steps=16)


async def triage(studio, ch, vid, cands, *, task_id) -> list[dict]:
    """返回合并后的 issue（dict），证据（fact_ids / quote）由代码合并，段落范围合并候选与方案提及段落。"""
    blocking = [c for c in cands if c.blocking]
    info = [c for c in cands if not c.blocking]
    issues = [{"kind": c.kind, "severity": c.severity, "action": "none", "edit_mode": "none", "pids": c.pids,
               "fact_ids": c.fact_ids, "canon_ops": [], "quote": c.quote, "message": c.message, "proposal": "",
               "alt": None, "key": c.key()} for c in info]
    if not blocking:
        return issues
    valid_pids = {p["pid"] for p in studio.chapters.paragraphs(vid)}
    numbered = {f"c{i + 1}": c for i, c in enumerate(blocking)}
    task = {"ch": ch, "entities": _entities_brief(studio, ch), "realms": studio.canon.realms(),
            "candidates": [{"id": k, **asdict(c)} for k, c in numbered.items()],
            "chapter": studio.chapters.numbered(vid)}
    out = await run_worker(studio, triage_role(studio, ch, valid_pids), task, task_id=task_id)
    for it in out["issues"]:
        group = [numbered[i] for i in it["from"]]
        first = group[0]
        act = it["action"]
        if act == "drop":
            edit_mode = "none"
        else:
            edit_mode = it.get("edit_mode") or (act if act in ("patch", "rewrite") else "patch")
        base_pids = [p for c in group for p in c.pids]
        extra_pids = list(it.get("target_pids") or [])
        if edit_mode == "patch":
            extra_pids += extract_mentioned_pids(it.get("proposal", ""), valid_pids)
        merged_pids = list(dict.fromkeys([*base_pids, *extra_pids]))
        if edit_mode == "patch" and not merged_pids:
            edit_mode = "rewrite"
        msg = (it.get("message") or "").strip() or "；".join(dict.fromkeys(c.message for c in group if c.message))
        issues.append({
            "kind": first.kind,
            "severity": it.get("severity") or max((c.severity for c in group), key=["low", "medium", "high"].index),
            "action": act,
            "edit_mode": edit_mode,
            "message": msg or it.get("proposal", "")[:120],
            "proposal": it.get("proposal", ""),
            "alt": (it.get("alt") or "").strip() or None,
            "pids": merged_pids,
            "fact_ids": list(dict.fromkeys(f for c in group for f in c.fact_ids)),
            "canon_ops": it.get("_clean_ops", []),
            "quote": first.quote,
            "key": first.key(),
        })
    return issues


async def repropose_issue(studio, issue_id: int, feedback: str) -> dict:
    """结合作者的自然语言修改意见，让 Editor 对照正文与设定重出一版可执行方案并落库。"""
    row = studio.db.one("SELECT * FROM issues WHERE id = ?", issue_id)
    if not row:
        raise ValueError(f"没有 #{issue_id} 这条问题")
    if not (feedback or "").strip():
        raise ValueError("请输入具体的修改意见")
    ch, vid = row["ch"], row["version"]
    valid_pids = {p["pid"] for p in studio.chapters.paragraphs(vid)}

    def validate_plan(out, task):
        if not (out.get("proposal") or "").strip():
            raise ToolError("proposal 不能为空")
        mode = out["edit_mode"]
        tpids = list(out.get("target_pids") or [])
        bad = set(tpids) - valid_pids
        if bad:
            raise ToolError(f"target_pids 里有本章不存在的段落编号：{sorted(bad)}")
        if mode == "patch":
            inferred = tpids or extract_mentioned_pids(out["proposal"], valid_pids) or json.loads(row["pids"])
            if not inferred:
                raise ToolError("edit_mode=patch 时必须在 target_pids 指定至少一个要修改的段落编号（或改用 rewrite）")
            out["_pids"] = list(dict.fromkeys(inferred))
        else:
            out["_pids"] = json.loads(row["pids"])
        out["_clean_ops"] = validate_canon_ops(out.get("canon_ops") or [], studio, ch)

    role = Role("editor_repropose", REPROPOSE_SYSTEM, "submit_plan", PLAN_SCHEMA, validate_plan,
                tools=("get_fact", "lookup_entity", "read_paragraph", "search_canon"), max_steps=10)
    fids = json.loads(row["fact_ids"])
    facts = [f"#{fid} {studio.canon.describe(f, ch)}" for fid in fids if (f := studio.canon.fact(fid))]
    task = {
        "ch": ch,
        "issue": {
            "id": row["id"], "kind": row["kind"], "severity": row["severity"], "message": row["message"],
            "current_edit_mode": row["edit_mode"] or row["action"],
            "current_pids": json.loads(row["pids"]),
            "current_proposal": row["proposal"],
            "current_alt": row["alt"],
            "current_canon_ops": json.loads(row["canon_ops"] or "[]"),
            "facts": facts,
        },
        "author_feedback": feedback.strip(),
        "entities": _entities_brief(studio, ch),
        "realms": studio.canon.realms(),
        "chapter": studio.chapters.numbered(vid),
    }
    out = await run_worker(studio, role, task, task_id=f"ch{ch}-v{vid}-issue{issue_id}-repropose")
    studio.db.x(
        "UPDATE issues SET edit_mode = ?, pids = ?, canon_ops = ?, proposal = ?, alt = NULL WHERE id = ?",
        out["edit_mode"], json.dumps(out["_pids"], ensure_ascii=False),
        json.dumps(out["_clean_ops"], ensure_ascii=False), out["proposal"].strip(), issue_id,
    )
    return dict(studio.db.one("SELECT * FROM issues WHERE id = ?", issue_id))
