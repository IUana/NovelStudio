"""文风与角色口吻蒸馏、跨书挂载融合与动态锚点组装（plans.kind='style'）。

三层结构 + 双层驱动：
1. 代码客观硬指标（metrics）：POV 视角、均段长、短段占比、对话占比、引号制式，由 style_lint 客观把关；
2. 双层定性规则：
   - 行文层（narrative_voice / pacing_habit / character_voices / dialogue_archetypes / banned_words）驱动 Writer；
   - 章法层（structural_craft）驱动 Story Architect 的粗纲与每章细纲（场面切入、悬念密度与章末钩子）；
3. 原味脱敏范例与动态 RAG 锚点（exemplars / style_rag）：优先按当章细纲从全局文风资产库向量召回最契合场面的 2–3 段脱敏片段。
"""
import json
import re

from .llmio import ask_json

QUOTE_RE = re.compile(r"“[^”]*”|「[^」]*」|『[^』]*』|‘[^’]*’|\"[^\"]*\"")
FP_IDIOM_RE = re.compile(r"(?:自我|忘我|敌我|你我|物我|大我|小我|故我|本我|超我|无我|唯我)")
SENT_SPLIT_RE = re.compile(r"[。！？!?…]+")
ACTION_RE = re.compile(r"[剑刀拳掌步冲退抓抬转身猛撞跑扣拔劈闪跃按推挡刺踢掠]")
ATMOS_RE = re.compile(r"[雨风夜灯雾影冷光静雪烟月霜云星火暗寒潮暮晨]")

DISTILL_SYSTEM = """[task:style_distill]
你是资深文学编辑，负责从作者已写的原稿中提炼「双层文风档案」与「角色口吻卡」，供后续章节续写或沉淀复用。
请结合给定的代码统计指标、已登记主要角色表和原稿抽样片段，只输出 JSON：
{
  "narrative_voice": "叙述腔调画像（用词冷暖、克制或浓烈程度、句式长短节奏、感官与环境描写习惯，120字内）",
  "pacing_habit": "叙事推进与段落呼吸感（对话与动作穿插方式、转场习惯，100字内）",
  "structural_craft": "场面切入角度、冲突蓄势方式与章末留白/悬念钩子习惯（100字内）",
  "dialogue_archetypes": "台词总体调性与常见人物说话节奏母版（80字内）",
  "character_voices": [
    {"entity": "人物实体id", "voice": "该角色说话句式长短、常用称谓、口癖或语气克制度、情绪外露方式及绝不会说的违和腔调（80字内）"}
  ],
  "banned_words": ["明显违背本书文风质感的腔调词或网文套话，2-6个词，原稿常用词切勿列入"]
}"""

REVISE_SYSTEM = """[task:style_revise]
你是资深文学编辑。下面是当前的「文风与角色口吻档案」以及作者的自然语言修改意见。
请按作者意见调整对应字段，未提及的部分保持原样。若作者明确要求切换第一/第三人称视角，请在 override_pov 填 "first" 或 "third"，否则填空字符串 ""。
只输出 JSON：
{
  "override_pov": "",
  "narrative_voice": "",
  "pacing_habit": "",
  "structural_craft": "",
  "dialogue_archetypes": "",
  "character_voices": [{"entity": "人物实体id", "voice": ""}],
  "banned_words": []
}"""

DERIVE_VOICES_SYSTEM = """[task:style_voices]
你是小说角色台词指导。当前新书已挂载一张外部「目标文风卡」，并且确定了本书的「世界圣经（人物与初始设定）」。
请结合文风卡的整体叙述调性、台词风格母版（dialogue_archetypes）以及本书各位主要人物的身份与目标，为本书主要角色量身定制符合该文风质感的「角色口吻卡」。
只输出 JSON：
{
  "character_voices": [
    {"entity": "人物实体id", "voice": "该角色在本书文风下的句式长短、称谓习惯、语气克制度与绝不会说的违和腔调（80字内）"}
  ]
}"""


def strip_quotes(text: str) -> str:
    """剥离成对引号内的台词/心声，避免把人物台词里的「我」误判成第一人称叙述。"""
    cleaned = QUOTE_RE.sub(" ", text or "")
    return re.sub(r"[“「『][^\n”」』]*$", " ", cleaned)


def has_unquoted_first_person(text: str) -> bool:
    """判断一段文字在引号之外是否出现了第一人称叙述代词「我」（排除忘我、自我等固定词）。"""
    unquoted = FP_IDIOM_RE.sub("  ", strip_quotes(text))
    return "我" in unquoted


def analyze_metrics(paragraphs: list[str]) -> dict:
    """纯代码统计原稿硬性文风指标。"""
    paras = [p.strip() for p in paragraphs if p and p.strip()]
    if not paras:
        return {"pov": "third", "para_count": 0, "avg_para_chars": 60.0, "short_para_ratio": 0.3,
                "long_para_ratio": 0.1, "dialogue_ratio": 0.3, "avg_sent_chars": 22.0, "quote_style": "“”"}
    full = "\n".join(paras)
    fp_paras = sum(1 for p in paras if has_unquoted_first_person(p))
    tp_paras = sum(1 for p in paras if any(w in strip_quotes(p) for w in ("他", "她")))
    is_first = (fp_paras / len(paras) >= 0.25) or (fp_paras >= 2 and fp_paras >= tp_paras * 0.5)
    lengths = [len(p) for p in paras]
    dlg_paras = sum(1 for p in paras if QUOTE_RE.search(p) or any(q in p for q in ("“", "「", "『", '"')))
    sents = [s.strip() for p in paras for s in SENT_SPLIT_RE.split(p) if len(s.strip()) >= 2]
    cjk_quotes = full.count("「") + full.count("『")
    cn_quotes = full.count("“")
    return {
        "pov": "first" if is_first else "third",
        "para_count": len(paras),
        "avg_para_chars": round(sum(lengths) / len(paras), 1),
        "short_para_ratio": round(sum(1 for n in lengths if n <= 45) / len(paras), 2),
        "long_para_ratio": round(sum(1 for n in lengths if n >= 140) / len(paras), 2),
        "dialogue_ratio": round(dlg_paras / len(paras), 2),
        "avg_sent_chars": round(sum(len(s) for s in sents) / len(sents), 1) if sents else 20.0,
        "quote_style": "「」" if cjk_quotes > cn_quotes else "“”",
    }


def _classify_window(text: str) -> str:
    if QUOTE_RE.search(text) or any(q in text for q in ("“", "「")):
        return "dialogue"
    if len(ACTION_RE.findall(text)) >= 2:
        return "action"
    if ATMOS_RE.search(text):
        return "atmosphere"
    return "action" if ACTION_RE.search(text) else "atmosphere"


def pick_exemplars(studio, chs: list[int], limit: int = 6) -> list[dict]:
    """从已定稿原稿中按「对话 / 动作 / 氛围」挑出原汁原味的代表性片段（优先近章兼顾开篇）。"""
    if not chs:
        return []
    ordered = list(dict.fromkeys([*reversed(chs[-10:]), chs[0], *chs]))
    buckets: dict[str, list[dict]] = {"dialogue": [], "action": [], "atmosphere": []}
    for min_len in (65, 20):
        for ch in ordered:
            vid = studio.chapters.current(ch)
            if not vid:
                continue
            ps = [p["text"].strip() for p in studio.chapters.paragraphs(vid) if p["text"].strip()]
            i = 0
            while i < len(ps):
                buf = [ps[i]]
                j = i + 1
                while j < len(ps) and sum(len(x) for x in buf) < 95 and sum(len(x) for x in buf) + len(ps[j]) <= 280:
                    buf.append(ps[j])
                    j += 1
                snippet = "\n".join(buf)
                if min_len <= len(snippet) <= 320:
                    kind = _classify_window(snippet)
                    if len(buckets[kind]) < 3 and all(snippet not in x["text"] and x["text"] not in snippet
                                                      for x in buckets[kind]):
                        buckets[kind].append({"kind": kind, "ch": ch, "text": snippet})
                i = j
        if sum(len(v) for v in buckets.values()) >= min(limit, 3):
            break

    out: list[dict] = []
    for round_idx in range(3):
        for kind in ("dialogue", "action", "atmosphere"):
            if round_idx < len(buckets[kind]) and len(out) < limit:
                out.append(buckets[kind][round_idx])
    return out


def _normalize_voices(studio, raw_voices: list) -> list[dict]:
    canon = studio.canon
    seen, clean = set(), []
    for item in raw_voices or []:
        if not isinstance(item, dict):
            continue
        eid = canon.resolve(item.get("entity", ""))
        ent = canon.entity(eid) if eid else None
        voice = (item.get("voice") or "").strip()
        if ent and ent["kind"] == "character" and voice and eid not in seen:
            seen.add(eid)
            clean.append({"entity": eid, "voice": voice[:200]})
    return clean


async def distill_style(studio, upto_ch: int, *, extra_hint: str = "") -> dict:
    """统计全部原稿硬指标 + 抽样提炼双层文风与角色口吻卡，存入 plans('style', 0)。"""
    chs = [c for c in studio.chapters.finals() if c <= upto_ch]
    all_paras = [p["text"] for ch in chs if (vid := studio.chapters.current(ch))
                 for p in studio.chapters.paragraphs(vid)]
    full_text = "\n".join(all_paras)
    metrics = analyze_metrics(all_paras)
    exemplars = pick_exemplars(studio, chs, limit=6)

    sample_chs = list(dict.fromkeys([*chs[:2], *chs[-4:]]))
    samples = []
    budget = 4500
    for ch in sample_chs:
        vid = studio.chapters.current(ch)
        if not vid or budget <= 0:
            continue
        txt = studio.chapters.text(vid)[:min(1100, budget)]
        samples.append(f"【第 {ch} 章片段】\n{txt}")
        budget -= len(txt)

    chars = [f"- {e['id']}（{e['name']}）" for e in studio.db.q(
        "SELECT id, name FROM entities WHERE kind = 'character' ORDER BY CASE tier WHEN 'main' THEN 0 ELSE 1 END, id"
    )[:12]]
    prompt_parts = [
        f"## 代码统计指标\n{json.dumps(metrics, ensure_ascii=False)}",
        "## 主要人物实体表\n" + ("\n".join(chars) or "（暂无）"),
        "## 原稿代表性片段\n" + ("\n\n".join(samples) or "（无）"),
    ]
    if extra_hint.strip():
        prompt_parts.append(f"## 作者补充偏好\n{extra_hint.strip()}")

    raw = await ask_json(studio.llm, DISTILL_SYSTEM, "\n\n".join(prompt_parts), purpose="style_distill")
    banned = [w.strip() for w in (raw.get("banned_words") or [])
              if isinstance(w, str) and len(w.strip()) >= 2 and full_text.count(w.strip()) == 0][:10]
    profile = {
        "source_kind": "manuscript",
        "asset_id": None,
        "asset_name": "原稿自蒸馏文风",
        "rag_enabled": False,
        "metrics": metrics,
        "narrative_voice": (raw.get("narrative_voice") or "克制自然，贴合原稿叙事语感").strip()[:300],
        "pacing_habit": (raw.get("pacing_habit") or "长短句结合，对话与动作交替推进").strip()[:240],
        "structural_craft": (raw.get("structural_craft") or "").strip()[:280],
        "dialogue_archetypes": (raw.get("dialogue_archetypes") or "").strip()[:280],
        "character_voices": _normalize_voices(studio, raw.get("character_voices")),
        "banned_words": banned,
        "exemplars": exemplars,
    }
    studio._save_plan("style", 0, profile, approved=1)
    return profile


async def revise_style(studio, feedback: str) -> dict:
    """按作者自然语言意见修订本书文风与角色口吻档案（仅改单书快照，不污染全局资产库）。"""
    cur = studio.plan("style") or {
        "source_kind": "custom",
        "metrics": {"pov": "third", "avg_para_chars": 70.0, "short_para_ratio": 0.3,
                    "dialogue_ratio": 0.3, "avg_sent_chars": 22.0, "quote_style": "“”"},
        "narrative_voice": "", "pacing_habit": "", "structural_craft": "", "dialogue_archetypes": "",
        "character_voices": [], "banned_words": [], "exemplars": [],
    }
    chars = [f"- {e['id']}（{e['name']}）" for e in studio.db.q(
        "SELECT id, name FROM entities WHERE kind = 'character' ORDER BY tier, id")]
    raw = await ask_json(
        studio.llm, REVISE_SYSTEM,
        f"## 主要人物实体表\n{chr(10).join(chars) or '（无）'}\n\n"
        f"## 当前文风档案\n{json.dumps({k: v for k, v in cur.items() if k != 'exemplars'}, ensure_ascii=False, indent=2)}\n\n"
        f"## 作者修改意见\n{feedback.strip()}",
        purpose="style_revise",
    )
    metrics = dict(cur.get("metrics") or {})
    if raw.get("override_pov") in ("first", "third"):
        metrics["pov"] = raw["override_pov"]
    updated = {
        **cur,
        "metrics": metrics,
        "narrative_voice": (raw.get("narrative_voice") or cur.get("narrative_voice", "")).strip(),
        "pacing_habit": (raw.get("pacing_habit") or cur.get("pacing_habit", "")).strip(),
        "structural_craft": (raw.get("structural_craft") or cur.get("structural_craft", "")).strip(),
        "dialogue_archetypes": (raw.get("dialogue_archetypes") or cur.get("dialogue_archetypes", "")).strip(),
        "character_voices": (_normalize_voices(studio, raw.get("character_voices"))
                             if "character_voices" in raw and raw.get("character_voices")
                             else cur.get("character_voices", [])),
        "banned_words": [w.strip() for w in (raw.get("banned_words") if "banned_words" in raw
                                             else cur.get("banned_words", [])) if isinstance(w, str) and w.strip()],
        "exemplars": cur.get("exemplars", []),
    }
    studio._save_plan("style", 0, updated, approved=1)
    return updated


async def derive_character_voices(studio, style: dict | None = None) -> list[dict]:
    """当新书挂载了跨书文风卡且已登记人物实体时，按文风卡的台词母版与本书 Bible 自动派生角色口吻卡。"""
    cur = style or studio.plan("style")
    if not cur:
        return []
    chars = studio.db.q(
        "SELECT id, name, aliases, tier FROM entities WHERE kind = 'character' "
        "ORDER BY CASE tier WHEN 'main' THEN 0 ELSE 1 END, id LIMIT 10"
    )
    if not chars:
        return []
    bible = studio.plan("bible") or {}
    init_lines = [
        f"- {s['entity']}·{s['slot']}" + (f"[{s['key']}]" if s.get("key") else "") + f" = {s['value']}"
        for s in (bible.get("initial") or [])
    ]
    char_lines = [
        f"- {c['id']}（{c['name']}，{'主角团' if c['tier'] == 'main' else '重要配角'}）"
        for c in chars
    ]
    prompt = "\n\n".join([
        f"## 本书故事前提\n{bible.get('premise') or studio.db.get('idea') or ''}",
        "## 本书登场角色\n" + "\n".join(char_lines),
        "## 角色初始设定与目标\n" + ("\n".join(init_lines[:20]) or "（无）"),
        f"## 目标文风叙述腔调\n{cur.get('narrative_voice', '')}",
        f"## 目标文风台词母版\n{cur.get('dialogue_archetypes') or cur.get('pacing_habit') or '贴合文风整体克制度与节奏'}",
    ])
    raw = await ask_json(studio.llm, DERIVE_VOICES_SYSTEM, prompt, purpose="style_voices")
    voices = _normalize_voices(studio, raw.get("character_voices"))
    if voices:
        updated = {**cur, "character_voices": voices}
        studio._save_plan("style", 0, updated, approved=1)
    return voices


def blend_style_cards(manuscript_style: dict, external_asset: dict) -> dict:
    """『保设定换文笔』融合：锁定原稿既有的人称、引号与角色基本口吻，叠加外部文风卡的修辞质感、章法与动态范例。"""
    ext_card = external_asset["card"]
    base_m = dict(manuscript_style.get("metrics") or {})
    ext_m = dict(ext_card.get("metrics") or {})
    merged_metrics = {
        **ext_m,
        "pov": base_m.get("pov") or ext_m.get("pov", "third"),
        "quote_style": base_m.get("quote_style") or ext_m.get("quote_style", "“”"),
    }
    merged_banned = list(dict.fromkeys([
        *(ext_card.get("banned_words") or []),
        *(manuscript_style.get("banned_words") or []),
    ]))[:14]
    return {
        "source_kind": "hybrid",
        "asset_id": external_asset["id"],
        "asset_name": f"融合：原稿底色 × {external_asset['name']}",
        "rag_enabled": bool(external_asset.get("rag_enabled")),
        "metrics": merged_metrics,
        "narrative_voice": ext_card.get("narrative_voice") or manuscript_style.get("narrative_voice", ""),
        "pacing_habit": ext_card.get("pacing_habit") or manuscript_style.get("pacing_habit", ""),
        "structural_craft": ext_card.get("structural_craft") or manuscript_style.get("structural_craft", ""),
        "dialogue_archetypes": ext_card.get("dialogue_archetypes") or manuscript_style.get("dialogue_archetypes", ""),
        "character_voices": list(manuscript_style.get("character_voices") or []),
        "banned_words": merged_banned,
        "exemplars": list(ext_card.get("exemplars") or manuscript_style.get("exemplars") or []),
    }


async def mount_style_asset(studio, asset_id: str, *, blend: bool = False, derive_voices: bool = True) -> dict:
    """将全局文风资产库中的某张文风卡挂载（或融合）到当前小说工程。"""
    asset = studio.style_lib.get_asset(asset_id)
    if not asset:
        raise ValueError(f"全局文风库中不存在文风卡：{asset_id}")
    cur = studio.plan("style")
    if blend and cur:
        profile = blend_style_cards(cur, asset)
    else:
        card = json.loads(json.dumps(asset["card"]))
        profile = {
            **card,
            "source_kind": asset["source_kind"],
            "asset_id": asset["id"],
            "asset_name": asset["name"],
            "rag_enabled": bool(asset.get("rag_enabled")),
            "character_voices": [],
        }
    studio._save_plan("style", 0, profile, approved=1)

    has_chars = bool(studio.db.one("SELECT 1 FROM entities WHERE kind = 'character' LIMIT 1"))
    if derive_voices and has_chars and not profile.get("character_voices"):
        voices = await derive_character_voices(studio, profile)
        if voices:
            profile["character_voices"] = voices
    return profile


async def export_book_style_to_library(studio, *, name: str = "", tags: list[str] | None = None) -> dict:
    """将当前小说（如导入残稿续写蒸馏出的个人风格）脱敏后一键沉淀进全局文风资产库。"""
    cur = studio.plan("style")
    if not cur:
        if studio.chapters.finals():
            cur = await distill_style(studio, max(studio.chapters.finals()))
        else:
            raise ValueError("当前书籍尚未生成文风档案，无法沉淀入库")

    # 利用本书已知实体注册表对 exemplars 做精准去专名处理
    ent_rows = studio.db.q("SELECT kind, name, aliases FROM entities")
    replacements: list[tuple[str, str]] = []
    char_idx = 0
    for r in ent_rows:
        placeholder = (
            ("某甲", "某乙", "某丙", "青年", "那人")[char_idx % 5] if r["kind"] == "character"
            else "某地" if r["kind"] == "location"
            else "某器物" if r["kind"] == "item"
            else "某秘术" if r["kind"] == "technique"
            else "某势力"
        )
        if r["kind"] == "character":
            char_idx += 1
        for nm in [r["name"], *json.loads(r["aliases"] or "[]")]:
            if nm and len(nm.strip()) >= 2:
                replacements.append((nm.strip(), placeholder))
    replacements.sort(key=lambda x: len(x[0]), reverse=True)

    def _scrub(text: str) -> str:
        out = text or ""
        for old, new in replacements:
            out = out.replace(old, new)
        return out

    clean_exs = [{"kind": e.get("kind", "atmosphere"), "ch": 0, "text": _scrub(e.get("text", ""))}
                 for e in (cur.get("exemplars") or []) if e.get("text")]
    voice_summary = "；".join(_scrub(v.get("voice", "")) for v in (cur.get("character_voices") or [])[:3])
    bible_title = (studio.plan("bible") or {}).get("title") or studio.home.name
    card_name = name.strip() or f"个人文风 · 《{bible_title}》"
    auto_tags = tags or [
        "第一人称" if (cur.get("metrics") or {}).get("pov") == "first" else "第三人称",
        "个人原稿沉淀",
    ]
    card = {
        "metrics": cur.get("metrics") or {},
        "narrative_voice": _scrub(cur.get("narrative_voice", "")),
        "pacing_habit": _scrub(cur.get("pacing_habit", "")),
        "structural_craft": _scrub(cur.get("structural_craft", "")),
        "dialogue_archetypes": cur.get("dialogue_archetypes") or voice_summary or "延续原稿人物台词简练度与呼吸感",
        "character_voices": [],
        "banned_words": list(cur.get("banned_words") or []),
        "exemplars": clean_exs,
    }
    return studio.style_lib.save_asset(
        name=card_name,
        source_kind="manuscript",
        source_ref=f"提取自工程《{bible_title}》",
        tags=auto_tags,
        card=card,
    )


def format_architect_style(studio) -> dict | None:
    """提取注入 Story Architect（OUTLINE / CH_PLAN）的章法结构与叙事节奏约束。"""
    style = studio.plan("style")
    if not style:
        return None
    craft = (style.get("structural_craft") or "").strip()
    pacing = (style.get("pacing_habit") or "").strip()
    voice = (style.get("narrative_voice") or "").strip()
    if not (craft or pacing):
        return None
    return {
        "style_name": style.get("asset_name") or "本书指定文风",
        "structural_craft": craft or pacing,
        "pacing_habit": pacing,
        "tone_hint": voice[:120],
    }


async def prefetch_style_rag(studio, ch: int, plan: dict | None) -> list[dict]:
    """写第 ch 章草稿前：若当前文风卡带有云端 Embedding 片段库，按本章细纲场面动态语义召回 Top-3 锚点并缓存。"""
    style = studio.plan("style")
    if not style or not plan:
        return []
    aid = style.get("asset_id")
    if not aid or not style.get("rag_enabled"):
        return []
    asset = studio.style_lib.get_asset(aid)
    if not asset or not asset.get("rag_enabled") or not studio.style_lib.embedder.is_configured():
        return []

    beat_text = "；".join(b.get("text", "") for b in plan.get("beats", []))
    pref_kinds = ["dialogue"]
    if ACTION_RE.search(beat_text):
        pref_kinds.append("action")
    if ATMOS_RE.search(beat_text):
        pref_kinds.append("atmosphere")
    pref_kinds.append("hook")

    hits = await studio.style_lib.retrieve_chunks(aid, beat_text, preferred_kinds=pref_kinds, top_k=3)
    if hits:
        studio.db.put(f"style_rag:{ch}", {"asset_id": aid, "exemplars": hits})
    return hits


def format_style_pack(studio, plan: dict, *, ch: int | None = None) -> str | None:
    """按本章登场人物与节拍类型，把文风档案与动态召回范例组装成注入 Writer Context Pack 的精炼段落。"""
    style = studio.plan("style")
    if not style:
        return None
    canon = studio.canon_for(ch) if ch else studio.canon
    m = style.get("metrics") or {}
    pov_desc = ("第一人称「我」主视角叙事" if m.get("pov") == "first"
                else "第三人称视角叙事（严禁在引号外的叙述句中出现第一人称「我」）")
    header_label = f"（当前挂载：{style['asset_name']}）" if style.get("asset_name") else ""
    lines = [
        f"- 视角与标点{header_label}：{pov_desc}；台词统一使用 {m.get('quote_style', '“”')} 引号",
        f"- 段落节奏：目标均段长约 {int(m.get('avg_para_chars', 70))} 字，"
        f"短段占比 {int(m.get('short_para_ratio', 0.3) * 100)}%，"
        f"含对话段占比 {int(m.get('dialogue_ratio', 0.3) * 100)}%，均句长约 {int(m.get('avg_sent_chars', 20))} 字",
    ]
    if style.get("narrative_voice"):
        lines.append(f"- 叙述腔调：{style['narrative_voice']}")
    if style.get("pacing_habit"):
        lines.append(f"- 行文呼吸：{style['pacing_habit']}")
    if style.get("structural_craft"):
        lines.append(f"- 场面章法：{style['structural_craft']}")
    if style.get("dialogue_archetypes") and not style.get("character_voices"):
        lines.append(f"- 台词母版：{style['dialogue_archetypes']}")
    if style.get("banned_words"):
        lines.append(f"- 禁用违和词：{'、'.join(style['banned_words'])}")

    in_scene = {c for s in plan.get("scenes", []) for c in s.get("characters", [])}
    # 口吻卡是全系列共用的；兜底的前三张也只从本视图可见的人物里挑，别部没引入的配角不出现（D43）
    voices = [v for v in style.get("character_voices") or [] if canon.entity(v["entity"])]
    matched = [v for v in voices if v["entity"] in in_scene] or voices[:3]
    if matched:
        lines.append("- 在场角色口吻卡：")
        for v in matched:
            lines.append(f"  · {canon.label(v['entity'])}：{v['voice']}")

    # 优先读取针对本章细纲动态向量召回的 RAG 文风片段，无则退回文风卡自带静态范例
    dynamic_exs = None
    if ch is not None:
        cached = studio.db.get(f"style_rag:{ch}")
        if isinstance(cached, dict) and cached.get("asset_id") == style.get("asset_id"):
            dynamic_exs = cached.get("exemplars")

    tag = {
        "dialogue": "对话范例", "action": "动作范例", "atmosphere": "氛围范例",
        "inner_monologue": "心理/冷评范例", "hook": "悬念钩子范例",
    }
    if dynamic_exs:
        lines.append("- 动态检索文风锚点（按本章细纲从参考库向量召回，仅模仿句式节奏与修辞质感，严禁照搬其中人物与事件）：")
        for e in dynamic_exs[:3]:
            loc_tag = f"·源第{e['ch']}章" if e.get("ch") else ""
            lines.append(f"  【{tag.get(e.get('kind'), '文风片段')}{loc_tag}】{e['text'][:240]}")
        return "\n".join(lines)

    exs = style.get("exemplars") or []
    if exs:
        beat_text = " ".join(b.get("text", "") for b in plan.get("beats", []))
        want_kinds = ["dialogue"]
        want_kinds.append("action" if ACTION_RE.search(beat_text) else "atmosphere")
        chosen = []
        for k in want_kinds:
            hit = next((e for e in exs if e.get("kind") == k and e not in chosen), None)
            if hit:
                chosen.append(hit)
        for e in exs:
            if len(chosen) >= 2:
                break
            if e not in chosen:
                chosen.append(e)
        lines.append("- 文风示范锚点（仅模仿句式节奏与冷暖质感，严禁照搬其中具体事件与台词）：")
        for e in chosen[:2]:
            ch_label = f"·第{e['ch']}章" if e.get("ch") else ""
            lines.append(f"  【{tag.get(e.get('kind'), '示范')}{ch_label}】{e['text'][:240]}")
    return "\n".join(lines)
