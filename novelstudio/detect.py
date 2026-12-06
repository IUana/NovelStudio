"""检测流水线（D11、D17）。全是状态机里的固定步骤，不是 agent：召回要稳定，就不能让模型决定「查不查」。

  ① 代码规则：在离散槽位上查（死人出场、境界倒退、无交代换地点、前传越过后传开头的状态）
  ② 约束扫描：把登场实体的生效事实逐条编号交给 LLM，问草稿有没有违反；输出必须带草稿引句 + fact_id
  ③ 动机 / 细纲覆盖：对照「目标」「已知信息」槽位和本章细纲
  ④ 文风 lint：纯规则，只提建议，不触发修订
  ⑤ 证据校验：引句必须是草稿原文、fact_id 必须是这次给出去的编号，否则整条丢弃并计数

「右手受伤 → 右手提石锁」这类隐式违反只有 ② 能抓到：草稿里不会出现「右手没受伤」这种状态陈述，
所以单靠「草稿抽取 vs canon 做 diff」是抓不到的。
"""
import json
import re
from dataclasses import dataclass, field

from .canon import DEAD
from .extract import extract
from .llmio import ask_json
from .style import has_unquoted_first_person
from .text import contains


@dataclass
class Candidate:
    kind: str                         # continuity | motivation | beat | style | thread
    message: str
    severity: str = "medium"          # low | medium | high
    quote: str | None = None
    pids: list[str] = field(default_factory=list)
    fact_ids: list[int] = field(default_factory=list)
    blocking: bool = True
    source: str = ""                  # rule:dead / scan / editorial / lint ...
    beat: str | None = None

    def key(self) -> str:
        """跨轮次识别「同一个问题」：同类型、同证据事实（或同一节拍）。复验靠它判断修好没有。"""
        return json.dumps([self.kind, sorted(self.fact_ids), self.beat,
                           None if self.fact_ids or self.beat else (self.quote or self.source)], ensure_ascii=False)


CONSTRAINT_SYSTEM = """[task:constraint_scan]
你是连续性审校员。下面是若干条编号的「生效事实」，它们在本章开始时成立；以及本章草稿（每段带 pid）。
逐条判断：草稿是否与某条事实矛盾——包括直接描述不符，也包括隐含违反
（例：事实是「右手骨裂，预计 30 天」，草稿写他用右手提起石锁）。
不算违反的情况：草稿在违反之前已经写出了状态变化（如先写伤愈）；或者「至今天数」已经超过「预计持续」，
这种情况请把 severity 标为 low，并在 why 里说明「可能已自然痊愈，建议补一句交代」。
只输出 JSON：{"violations":[{"fact_id":数字,"quote":"草稿里逐字摘抄的那一句","why":"","severity":"low|medium|high"}]}
没有就输出 {"violations":[]}。"""

EDITORIAL_SYSTEM = """[task:editorial]
你是动机与细纲审校员。检查以下事项，输出 JSON：
1. motivation：人物行为是否与其「目标」「已知信息」矛盾——依据他不该知道的信息行动，
   或做出与已登记目标相反的事却没有铺垫。每条给出草稿引句和相关 fact_id。
2. beats：本章细纲的每个节拍是否在草稿里写到了；写到了给出引句，没写到 covered=false。
3. voice_drift（仅当输入提供了「角色口吻卡」时检查）：在场角色的台词或言行是否严重违背其原稿口吻画像（明显 OOC 才报，轻微措辞差异不报），每条必须给出草稿逐字引句 quote。
格式：{"motivation":[{"quote":"","fact_ids":[数字],"why":"","severity":"low|medium|high"}],
       "beats":[{"beat":"b1","covered":true,"quote":""}],
       "voice_drift":[{"entity":"人物id","quote":"","why":"","severity":"low|medium|high"}]}"""

CLICHES = ("不禁", "仿佛", "心中一凛", "嘴角勾起一抹", "眼中闪过一丝", "倒吸一口凉气", "不由得", "一股莫名的")


def _first_mention(chapters, vid, names, scene=None):
    for p in chapters.paragraphs(vid):
        if (scene is None or p["scene"] == scene) and any(n in p["text"] for n in names):
            n = next(n for n in names if n in p["text"])
            i = p["text"].index(n)
            return p["pid"], p["text"][max(0, i - 8): i + 24]
    return None, None


def rule_checks(studio, ch, vid, draft: dict) -> list[Candidate]:
    canon, chapters = studio.canon_for(ch), studio.chapters
    out = []
    scenes = chapters.scenes(vid)
    moved = {d["entity"] for d in draft["deltas"] if d["slot"] == "位置"}
    for s in scenes:
        for c in s["characters"]:
            names = canon.names(c)
            dead = [f for f in canon.state_after(ch - 1, c, "生死") if f["value"] in DEAD]
            if dead:
                pid, quote = _first_mention(chapters, vid, names, s["id"])
                out.append(Candidate("continuity", f"{canon.label(c)} 在第{dead[0]['from_ch']}章已死亡，却在场景 {s['id']} 出场",
                                     "high", quote, [pid] if pid else [], [dead[0]["id"]], source="rule:dead"))
            loc = canon.state_after(ch - 1, c, "位置")
            if loc and s["location"] and loc[0]["value"] != s["location"] and c not in moved:
                pid, quote = _first_mention(chapters, vid, names, s["id"])
                out.append(Candidate("continuity",
                                     f"{canon.label(c)} 上一章在{canon.label(loc[0]['value'])}，本章直接出现在"
                                     f"{canon.label(s['location'])}，正文没有交代行程", "medium", quote,
                                     [pid] if pid else [], [loc[0]["id"]], source="rule:teleport"))
    for d in draft["deltas"]:
        if d["slot"] != "境界" or d["op"] != "set":
            continue
        cur = canon.state_after(ch - 1, d["entity"], "境界")
        new_rank, old_rank = canon.realm_rank(d["value"]), canon.realm_rank(cur[0]["value"]) if cur else None
        if cur and new_rank is not None and old_rank is not None and new_rank < old_rank:
            out.append(Candidate("continuity", f"{canon.label(d['entity'])} 的境界从{cur[0]['value']}倒退到{d['value']}",
                                 "high", d["quote"], [d["pid"]], [cur[0]["id"]], source="rule:realm"))
    return out + endstate_checks(canon, draft)


def endstate_checks(canon, draft: dict) -> list[Candidate]:
    """前传的终点约束（D38）：时间轴上更晚的部开头是什么状态，前传就不能越过它。只查单调槽位：
    境界不能高于后面那部第一次出现时的境界；后面那部还有戏份的人，前传里不能死。
    Writer 和 context pack 看不到更晚的部（防剧透），这条约束只在检测时由代码给出。"""
    limits = canon.end_constraints()
    out = []
    for d in draft["deltas"]:
        if d["op"] != "set":
            continue
        name = canon.label(d["entity"])
        lim = limits.get((d["entity"], d["slot"]))
        if d["slot"] == "境界" and lim:
            new, cap = canon.realm_rank(d["value"]), canon.realm_rank(lim["value"])
            if new is not None and cap is not None and new > cap:
                out.append(Candidate("continuity", f"{name} 在时间线上后面的部开头才是{lim['value']}，"
                                     f"这里却已经到了{d['value']}", "high", d["quote"], [d["pid"]], source="rule:endstate"))
        elif d["slot"] == "生死" and d["value"] in DEAD and canon.appears_later(d["entity"]):
            out.append(Candidate("continuity", f"{name} 在时间线上后面的部里还有戏份，这里不能写死",
                                 "high", d["quote"], [d["pid"]], source="rule:endstate"))
    return out


def _suppressed(studio, ch) -> set[int]:
    """裁决为「检测错误」或「有意为之」的事实，在同一章不再重复报（D13）。"""
    rows = studio.db.q(
        "SELECT fact_ids FROM issues WHERE ch = ? AND status = 'ruled' AND ruling IN ('detector_error', 'intentional')",
        ch)
    return {fid for r in rows for fid in json.loads(r["fact_ids"])}


def constraint_facts(studio, ch, vid, extra=()) -> list:
    """登场实体（场景名单 + 正文提到的名字）在上一章末的生效事实。extra：影响分析时把本章的手动裁定也算进去。"""
    canon, chapters = studio.canon_for(ch), studio.chapters
    present = set(canon.mentioned(chapters.text(vid)))
    for s in chapters.scenes(vid):
        present |= set(s["characters"])
    skip = _suppressed(studio, ch)
    facts = [f for e in sorted(present) for f in canon.state_after(ch - 1, e) if f["id"] not in skip]
    return facts + [f for f in extra if f["id"] not in skip]


async def constraint_scan(studio, ch, vid, facts) -> list[Candidate]:
    if not facts:
        return []
    canon = studio.canon_for(ch)
    listing = "\n".join(f"#{f['id']} {canon.describe(f, ch)}" for f in facts)
    data = await ask_json(studio.llm, CONSTRAINT_SYSTEM,
                          f"## 生效事实\n{listing}\n\n## 第 {ch} 章草稿\n{studio.chapters.numbered(vid)}",
                          purpose="constraint_scan")
    return [Candidate("continuity", v.get("why", ""), v.get("severity", "medium"), v.get("quote"),
                      fact_ids=[v.get("fact_id")], source="scan") for v in data.get("violations", [])]


async def editorial(studio, ch, vid) -> list[Candidate]:
    canon, db = studio.canon_for(ch), studio.db
    plan = json.loads(db.one("SELECT body FROM plans WHERE kind = 'ch_plan' AND ch = ?", ch)["body"])
    people = {c for s in plan["scenes"] for c in s["characters"]} | set(canon.mentioned(studio.chapters.text(vid), "character"))
    facts = [f for c in sorted(people) for f in canon.state_after(ch - 1, c) if f["slot"] in ("目标", "已知信息")]
    beats = "\n".join(f"{b['id']}：{b['text']}" for b in plan["beats"])
    listing = "\n".join(f"#{f['id']} {canon.describe(f)}" for f in facts) or "（无）"
    prompt_blocks = [f"## 人物目标与已知信息\n{listing}", f"## 本章细纲\n{beats}"]
    style = studio.plan("style")
    if style:
        voices = [f"- {v['entity']}（{canon.label(v['entity'])}）：{v['voice']}"
                  for v in style.get("character_voices", []) if v["entity"] in people]
        if voices:
            prompt_blocks.append("## 角色口吻卡（仅明显 OOC 时在 voice_drift 报告）\n" + "\n".join(voices))
    prompt_blocks.append(f"## 草稿\n{studio.chapters.numbered(vid)}")
    data = await ask_json(studio.llm, EDITORIAL_SYSTEM, "\n\n".join(prompt_blocks), purpose="editorial")
    out = [Candidate("motivation", m.get("why", ""), m.get("severity", "medium"), m.get("quote"),
                     fact_ids=list(m.get("fact_ids") or []), source="editorial") for m in data.get("motivation", [])]
    known = {b["id"] for b in plan["beats"]}
    for b in data.get("beats", []):
        if not b.get("covered", True) and b.get("beat") in known:
            text = next(x["text"] for x in plan["beats"] if x["id"] == b["beat"])
            out.append(Candidate("beat", f"细纲节拍 {b['beat']} 没有写到：{text}", "medium", beat=b["beat"],
                                 source="editorial"))
    if style:
        for v in data.get("voice_drift", []) or []:
            sev = v.get("severity", "medium")
            who = canon.label(canon.resolve(v.get("entity", "")) or v.get("entity", ""))
            why = (v.get("why") or "").strip()
            msg = f"{who}口吻偏离原稿设定：{why}" if who else f"角色口吻偏离原稿：{why}"
            out.append(Candidate("style", msg, sev, v.get("quote"),
                                 blocking=sev in ("medium", "high"), source="editorial:voice"))
    return out


def style_lint(studio, vid) -> list[Candidate]:
    out = []
    paras = studio.chapters.paragraphs(vid)
    text = "".join(p["text"] for p in paras)
    for w in CLICHES:
        n = text.count(w)
        if n >= 3:
            pids = [p["pid"] for p in paras if w in p["text"]][:5]
            out.append(Candidate("style", f"「{w}」出现 {n} 次，读起来像模板化的 AI 腔", "low", pids=pids,
                                 blocking=False, source="lint"))
    heads: dict[str, list] = {}
    for p in paras:
        h = re.sub(r"\W", "", p["text"])[:4]
        if len(h) == 4:
            heads.setdefault(h, []).append(p["pid"])
    for h, pids in heads.items():
        if len(pids) >= 3:
            out.append(Candidate("style", f"{len(pids)} 段都以「{h}」开头", "low", pids=pids, blocking=False,
                                 source="lint"))
    style = studio.plan("style")
    if style:
        pov = (style.get("metrics") or {}).get("pov")
        fp_pids = [p["pid"] for p in paras if has_unquoted_first_person(p["text"])]
        if pov == "third" and fp_pids:
            out.append(Candidate(
                "style",
                f"原稿为第三人称视角，但草稿在引号外叙述中出现了第一人称「我」（段落 {', '.join(fp_pids[:5])}）",
                "high", pids=fp_pids[:6], blocking=True, source="lint:pov",
            ))
        elif pov == "first" and paras and not fp_pids:
            out.append(Candidate(
                "style",
                "原稿为第一人称「我」主视角叙事，但本章草稿全程缺少第一人称叙述视角",
                "high", pids=[paras[0]["pid"]], blocking=True, source="lint:pov",
            ))
        for bw in style.get("banned_words") or []:
            hit_pids = [p["pid"] for p in paras if bw and bw in p["text"]]
            if hit_pids:
                out.append(Candidate(
                    "style",
                    f"出现了本书文风档案禁用词「{bw}」（段落 {', '.join(hit_pids[:5])}），请替换为贴合原稿质感的表达",
                    "medium", pids=hit_pids[:6], blocking=True, source=f"lint:banned:{bw}",
                ))
    return out


def verify(studio, vid, cands: list[Candidate], allowed_facts: set[int]) -> list[Candidate]:
    """证据校验：模型给出的每条证据都要能在数据里找到。找不到的不是「低置信度」，而是直接不要。"""
    text, keep = studio.chapters.text(vid), []
    for c in cands:
        if c.quote is not None:
            pid = studio.chapters.locate(vid, c.quote) if contains(text, c.quote) else None
            if not pid:
                studio.db.log("evidence_rejected", version=vid, why="quote", kind=c.kind, quote=c.quote)
                continue
            c.pids = list(dict.fromkeys([pid, *c.pids]))
        if c.fact_ids and not set(c.fact_ids) <= allowed_facts:
            studio.db.log("evidence_rejected", version=vid, why="fact_id", kind=c.kind, fact_ids=c.fact_ids)
            continue
        if (c.kind in ("continuity", "motivation") or c.source == "editorial:voice") and c.quote is None:
            continue  # 一致性与口吻偏离问题必须能指到原文
        keep.append(c)
    return keep


async def detect(studio, ch, vid, *, extra_facts=(), editorial_checks=True) -> list[Candidate]:
    draft = await extract(studio, ch, vid)
    facts = constraint_facts(studio, ch, vid, extra_facts)
    allowed = {f["id"] for f in facts} | {f["id"] for f in studio.canon_for(ch).state_after(ch - 1)}
    cands = rule_checks(studio, ch, vid, draft)
    cands += await constraint_scan(studio, ch, vid, facts)
    if editorial_checks:
        cands += await editorial(studio, ch, vid)
        cands += style_lint(studio, vid)
    return verify(studio, vid, cands, allowed)