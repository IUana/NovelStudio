"""残稿续写与提纲重构思导入流水线（D26）：解析分章 → 落库定稿 → 反推设定集 → 冷热分层抽取 → 文风蒸馏 → 续写粗纲。

设计要点：
1. 三种模式合一：`--manuscript`（残稿续写）、`--outline`（按提纲重新开书）、两者同传（残稿 + 原提纲融合，冲突处以已写正文为准）。
2. 冷热分层自适应抽取：30 章以内逐章精抽；超过 30 章时，前 K-15 章以 5 章一批提取核心状态跃迁与摘要（冷区），
   最后 15 章逐章全量精抽增量与伏笔备注（热区），再跑一遍十章卷宗浓缩与 canon.replay()，百章残稿也能稳健吞下。
3. 断点续传：每个阶段与抽取游标实时写进 kv，中途断网或超预算后重跑同一条 import 命令即可原地接着跑。
"""
import json
import re
from pathlib import Path

from . import extract as ex
from .architect import BIBLE, OUTLINE, apply_bible
from .canon import SLOTS
from .context import ensure_arc_summaries
from .llmio import ask_json
from .style import distill_style, format_architect_style, mount_style_asset
from .workers import run_worker

COLD_THRESHOLD = 30
HOT_WINDOW = 15
BATCH_SIZE = 5

CN_NUM = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
          "六": 6, "七": 7, "八": 8, "九": 9}
CN_UNIT = {"十": 10, "百": 100, "千": 1000, "万": 10000}

CHAPTER_HEAD_RE = re.compile(
    r"^\s*(?:#{1,4}\s*)?(?:第\s*([零〇一二两三四五六七八九十百千万0-9]+)\s*[章节回幕卷部篇]|"
    r"[Cc][Hh][Aa][Pp][Tt][Ee][Rr]\s+(\d+))(?:[\s：:、·.\-—]+([^\n]{0,50}))?\s*$"
)
MD_H2_RE = re.compile(r"^\s*##\s+([^\n#]{1,50})\s*$")
BOOK_TITLE_RE = re.compile(r"^\s*(?:#\s*)?《([^》\n]{1,40})》\s*$")

BATCH_EXTRACT_SYSTEM = """[task:extract_batch]
你是小说的远期章节批量 canon 抽取器：阅读连续若干章正文节选，按章提取关键状态变化、伏笔动作、故事内天数与单章摘要，输出 JSON。
槽位只能用：{slots}。其中 伤势/持有物/关系/已知信息 必须带 key。
规则：
- 只记正文里明确写出的重要变化，每条 delta / thread 必须附对应章节里的逐字引句 quote（至少 6 个字）。
- entity 用实体表里的 id；新出现且后续重要的角色/地点/物品放进顶层 new_entities，新称呼放进 new_aliases。
- chapters 数组必须包含本次输入的每一个章节号 ch，给出 100 字内 summary 与递增的 story_day。
输出格式：
{{"new_entities":[{{"id","kind","name","ch","quote"}}],"new_aliases":[{{"entity","alias","ch","quote"}}],
  "chapters":[{{"ch":1,"story_day":1,"summary":"","deltas":[{{"entity","slot","key","op","value","days","quote"}}],
                "threads":[{{"thread","kind","quote"}}]}}]}}"""


def read_text_auto(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def cn_to_int(token: str) -> int:
    token = (token or "").strip()
    if token.isdigit():
        return int(token)
    total, section, num = 0, 0, 0
    for ch in token:
        if ch in CN_NUM:
            num = CN_NUM[ch]
        elif ch in CN_UNIT:
            unit = CN_UNIT[ch]
            if unit == 10000:
                section = (section + num) * unit
                total += section
                section = 0
            else:
                section += (num or 1) * unit
            num = 0
    return total + section + num


def _natural_file_key(path: Path) -> tuple:
    stem = path.stem
    m = re.search(r"(\d+)", stem)
    if m:
        return (0, int(m.group(1)), stem)
    m_cn = re.search(r"第\s*([零〇一二两三四五六七八九十百千万]+)\s*[章节回]", stem)
    if m_cn:
        return (0, cn_to_int(m_cn.group(1)), stem)
    return (1, 0, stem)


def _split_paragraphs(text: str) -> list[str]:
    out = []
    for line in re.split(r"\r?\n+", text or ""):
        clean = line.strip().lstrip("\u3000").strip()
        if clean:
            out.append(clean)
    return out


def _chunk_paragraphs(paras: list[str], chunk_chars: int) -> list[dict]:
    chapters, buf, size = [], [], 0
    for p in paras:
        if buf and size + len(p) > chunk_chars and size >= int(chunk_chars * 0.5):
            chapters.append({"ch": len(chapters) + 1, "title": "", "paragraphs": buf})
            buf, size = [], 0
        buf.append(p)
        size += len(p)
    if buf:
        chapters.append({"ch": len(chapters) + 1, "title": "", "paragraphs": buf})
    return chapters


def parse_manuscript(source: str | Path, *, chunk_chars: int = 3000) -> list[dict]:
    """把单文件（.txt / .md）或分章文件夹解析为有序章节列表 [{"ch", "title", "paragraphs"}]。"""
    p = Path(source)
    if not p.exists():
        raise ValueError(f"找不到原稿路径：{p}")

    if p.is_dir():
        files = [f for f in p.iterdir()
                 if f.is_file() and f.suffix.lower() in (".txt", ".md") and f.name.lower() != "review.md"]
        files.sort(key=_natural_file_key)
        if not files:
            raise ValueError(f"目录 {p} 下没有找到 .txt 或 .md 章节文件")
        chapters = []
        for f in files:
            lines = read_text_auto(f).splitlines()
            title = ""
            start_idx = 0
            for idx, ln in enumerate(lines):
                if not ln.strip():
                    continue
                m = CHAPTER_HEAD_RE.match(ln) or MD_H2_RE.match(ln)
                if m:
                    title = (m.groups()[-1] or "").strip()
                    start_idx = idx + 1
                elif ln.lstrip().startswith("# "):
                    title = ln.lstrip()[2:].strip()
                    start_idx = idx + 1
                else:
                    title = re.sub(r"^\d+[_\-\s.]*", "", f.stem).strip()
                break
            paras = _split_paragraphs("\n".join(lines[start_idx:]))
            if paras:
                chapters.append({"ch": len(chapters) + 1, "title": title, "paragraphs": paras})
        if not chapters:
            raise ValueError(f"目录 {p} 中的文件内容为空")
        return chapters

    raw = read_text_auto(p)
    lines = raw.splitlines()
    # 剥离首行《书名》标题
    first_nonempty = next((i for i, ln in enumerate(lines) if ln.strip()), None)
    if first_nonempty is not None and BOOK_TITLE_RE.match(lines[first_nonempty]):
        lines = lines[first_nonempty + 1:]

    # 优先识别「第X章 / Chapter X」，若全文无标准章头则退回识别二级标题 ##
    heads = []
    for i, ln in enumerate(lines):
        m = CHAPTER_HEAD_RE.match(ln)
        if m:
            heads.append((i, (m.group(3) or "").strip()))
    if not heads:
        md_heads = [(i, m.group(1).strip()) for i, ln in enumerate(lines) if (m := MD_H2_RE.match(ln))]
        if len(md_heads) >= 2:
            heads = md_heads

    if heads:
        chapters = []
        for idx, (line_no, title) in enumerate(heads):
            end_no = heads[idx + 1][0] if idx + 1 < len(heads) else len(lines)
            paras = _split_paragraphs("\n".join(lines[line_no + 1: end_no]))
            if paras:
                chapters.append({"ch": len(chapters) + 1, "title": title, "paragraphs": paras})
        if chapters:
            return chapters

    paras = _split_paragraphs("\n".join(lines))
    if not paras:
        raise ValueError(f"原稿文件为空：{p}")
    return _chunk_paragraphs(paras, chunk_chars)


def _manuscript_digest(studio, K: int, titles: dict[str, str], budget: int = 8000) -> dict:
    """为反推设定集挑选高覆盖度的原稿样本（首尾重点采样 + 中段均匀抽样）。"""
    if K <= 6:
        pick = list(range(1, K + 1))
    else:
        step = max(1, (K - 4) // 4)
        mids = list(range(3, K - 2, step))[:4]
        pick = sorted({1, 2, *mids, K - 2, K - 1, K})
    per_ch = max(400, budget // max(1, len(pick)))
    samples = []
    for ch in pick:
        vid = studio.chapters.current(ch)
        txt = studio.chapters.text(vid) if vid else ""
        if len(txt) > per_ch:
            half = per_ch // 2
            txt = txt[:half] + "\n……\n" + txt[-half:]
        samples.append({"ch": ch, "title": titles.get(str(ch), ""), "excerpt": txt})
    return {
        "written_chapters": K,
        "chapter_titles": [{"ch": c, "title": titles.get(str(c), "")} for c in range(1, K + 1) if titles.get(str(c))],
        "sampled_excerpts": samples,
    }


def _condense_for_batch(studio, ch: int, vid: int, max_chars: int = 1400) -> str:
    txt = studio.chapters.text(vid)
    if len(txt) <= max_chars:
        return txt
    paras = [p["text"] for p in studio.chapters.paragraphs(vid)]
    head = "\n".join(paras[:3])[:max_chars // 2]
    tail = "\n".join(paras[-3:])[-(max_chars // 2):]
    return f"{head}\n……\n{tail}"


async def extract_cold_batch(studio, batch_chs: list[int]):
    """冷区 5 章合批抽取：单次调用拿到多章重大状态跃迁与摘要，再逐章走原句校验与幂等入库。"""
    canon, db = studio.canon, studio.db
    ents = [f"- {e['id']}（{e['kind']}）{e['name']}" + (f"，别名：{'、'.join(json.loads(e['aliases']))}"
                                                        if json.loads(e["aliases"]) else "")
            for e in db.q("SELECT * FROM entities ORDER BY kind, id")]
    threads = [f"- {t['id']}：{t['title']}（计划第{t['plant_ch']}章埋→第{t['payoff_ch']}章收）"
               for t in db.q("SELECT * FROM threads ORDER BY id")]
    ch_blocks = []
    for ch in batch_chs:
        vid = studio.chapters.current(ch)
        ch_blocks.append(f"### 第 {ch} 章\n{_condense_for_batch(studio, ch, vid)}")

    prompt = "\n\n".join([
        f"批次章节：第 {batch_chs[0]}–{batch_chs[-1]} 章（起始故事天数：{canon.story_day(batch_chs[0] - 1) or 0}）",
        "## 实体表\n" + ("\n".join(ents) or "（无）"),
        "## 境界表\n" + (" < ".join(canon.realms()) or "（无等级体系）"),
        "## 线索表\n" + ("\n".join(threads) or "（无）"),
        "## 各章正文节选\n" + "\n\n".join(ch_blocks),
    ])
    raw = await ask_json(studio.llm, BATCH_EXTRACT_SYSTEM.format(slots="、".join(SLOTS)), prompt,
                         purpose="extract_batch")
    by_ch = {int(item["ch"]): item for item in (raw.get("chapters") or []) if isinstance(item, dict) and "ch" in item}
    top_new_ents = raw.get("new_entities") or []
    top_new_aliases = raw.get("new_aliases") or []

    for ch in batch_chs:
        vid = studio.chapters.current(ch)
        item = by_ch.get(ch, {})
        single_raw = {
            "deltas": item.get("deltas") or [],
            "notes": item.get("notes") or [],
            "threads": item.get("threads") or [],
            "new_entities": [e for e in top_new_ents if int(e.get("ch") or ch) == ch] + (item.get("new_entities") or []),
            "new_aliases": [a for a in top_new_aliases if int(a.get("ch") or ch) == ch] + (item.get("new_aliases") or []),
            "story_day": item.get("story_day"),
            "summary": item.get("summary") or f"第{ch}章原稿摘要",
        }
        result = ex.validate(studio, ch, vid, single_raw)
        if not result["summary"]:
            result["summary"] = (studio.chapters.text(vid)[:80] + "……")
        db.put(f"extraction:{vid}", result)
        ex.apply(studio, ch, vid, result)


def _reconcile_manuscript_threads(studio, K: int):
    """对齐设定集里标记在已写残稿区间（<= K）埋设或回收的线索，防止因引句未命中在续写章误报『未埋设』。"""
    if K <= 0:
        return
    status = studio.canon.thread_status(K)
    for t in studio.db.q("SELECT * FROM threads"):
        st = status.get(t["id"])
        if not st:
            continue
        if t["plant_ch"] <= K and st["planted"] is None:
            pch = max(1, min(K, t["plant_ch"]))
            vid = studio.chapters.current(pch)
            if vid:
                studio.db.x("INSERT INTO thread_events(thread, ch, version, kind, quote) VALUES (?,?,?,?,?)",
                            t["id"], pch, vid, "plant", "（原稿已埋设）")
        if t["payoff_ch"] <= K and st["resolved"] is None:
            rch = max(1, min(K, t["payoff_ch"]))
            vid = studio.chapters.current(rch)
            if vid:
                studio.db.x("INSERT INTO thread_events(thread, ch, version, kind, quote) VALUES (?,?,?,?,?)",
                            t["id"], rch, vid, "resolve", "（原稿已回收）")


def cutoff_snapshot(studio, K: int) -> dict:
    """汇总第 K 章定稿末的全书接管快照，供续写粗纲规划与审阅单复用。"""
    canon, db = studio.canon, studio.db
    mains = [e["id"] for e in db.q("SELECT id FROM entities WHERE tier = 'main' ORDER BY kind, id")]
    state = [canon.describe(f, K + 1) for eid in mains for f in canon.state_after(K, eid)]
    open_threads = [
        {"id": s["id"], "title": s["title"], "planted_ch": s["planted"], "payoff_ch": s["payoff_ch"]}
        for s in canon.thread_status(K).values() if s["resolved"] is None
    ]
    recent = [{"ch": r["ch"], "summary": r["summary"]}
              for r in reversed(db.q("SELECT ch, summary FROM chapters WHERE final = 1 AND ch <= ? ORDER BY ch DESC LIMIT 5", K))]
    arcs = [{"range": f"{r['start_ch']}-{r['end_ch']}", "summary": r["summary"]}
            for r in db.q("SELECT * FROM arcs WHERE end_ch <= ? ORDER BY start_ch", K)]
    last_vid = studio.chapters.current(K)
    tail = studio.chapters.text(last_vid)[-600:] if last_vid else ""
    return {"written_ch": K, "state": state, "open_threads": open_threads, "arcs": arcs, "recent": recent, "tail": tail}


async def build_continuation_outline(studio, K: int, *, outline_material: str = "", prompt: str = "",
                                     current_future: list[dict] | None = None, feedback: str = "") -> dict:
    """保持 1..K 已写章节条目不动，仅规划（或按作者意见修订）K+1..N 的后续粗纲并拼接成完整粗纲。"""
    titles = studio.db.get("ingest:titles") or {}
    written_rows = {r["ch"]: r["summary"] for r in studio.db.q("SELECT ch, summary FROM chapters WHERE ch <= ?", K)}
    written_entries = [
        {"ch": c, "title": titles.get(str(c), ""), "summary": written_rows.get(c) or f"第{c}章（已写原稿）", "act": "已写原稿"}
        for c in range(1, K + 1)
    ]
    task = {
        "bible": studio.plan("bible"),
        "from_ch": K + 1,
        "n_chapters": studio.n,
        "written_summaries": written_entries[-10:],
        "state_at_cutoff": cutoff_snapshot(studio, K),
    }
    if outline_material.strip():
        task["outline_material"] = outline_material.strip()[:8000]
        task["conflict_rule"] = "原提纲与已写残稿（state_at_cutoff / written_summaries）冲突处，一律以已写残稿既成事实为准"
    if prompt.strip():
        task["author_prompt"] = prompt.strip()
    if current_future is not None and feedback.strip():
        task["current_outline"] = {"chapters": current_future}
        task["author_feedback"] = feedback.strip()
    if craft := format_architect_style(studio):
        task["style_craft"] = craft

    future = await run_worker(studio, OUTLINE, task, task_id="import-outline")
    full = {"chapters": written_entries + sorted(future["chapters"], key=lambda x: x["ch"])}
    studio._save_plan("outline", 0, full, approved=0)
    return full


async def import_project(studio, *, manuscript: str | Path | None = None, outline_doc: str | Path | None = None,
                         prompt: str = "", total_chapters: int | None = None,
                         style_asset_id: str | None = None, blend_style: bool = True) -> dict:
    """统一导入入口：支持残稿续写、按提纲重开书、残稿+旧提纲融合续写及挂载/融合全局文风卡，支持崩溃断点续传。"""
    if not manuscript and not outline_doc:
        raise ValueError("请至少提供 --manuscript（未写完的原稿文件/目录）或 --outline（提纲文件）之一")

    db = studio.db
    if studio.chapters.finals() and not db.get("ingest:source"):
        raise ValueError("当前工程目录已有非导入的定稿章节；为免覆盖现有作品，请换用新的 --home 目录")

    parsed = parse_manuscript(manuscript) if manuscript else []
    K = len(parsed)
    outline_text = read_text_auto(Path(outline_doc)).strip() if outline_doc else ""
    if outline_doc and not outline_text:
        raise ValueError(f"提纲文件为空：{outline_doc}")

    if total_chapters is not None:
        if K > 0 and total_chapters <= K:
            raise ValueError(f"目标总章数（{total_chapters}）必须大于已导入的原稿章数（{K}）")
        studio.n = total_chapters
    elif K > 0 and studio.n <= K:
        studio.n = K + 20
    db.put("n_chapters", studio.n)

    mode = ("manuscript+outline" if (manuscript and outline_doc)
            else "manuscript" if manuscript else "outline")
    sig = {"mode": mode, "manuscript": str(Path(manuscript).resolve()) if manuscript else "",
           "outline": str(Path(outline_doc).resolve()) if outline_doc else "", "written_ch": K}
    prev_sig = db.get("ingest:source")
    if prev_sig and prev_sig != sig and studio.chapters.finals():
        raise ValueError("当前目录存在另一份未完成的导入记录，请使用新的 --home 目录或继续原导入")
    db.put("ingest:source", sig)

    # 1. 原稿段落入库并锁定为已定稿版本（保留段落 pid 供溯源）
    if K > 0 and not db.get("ingest:chapters_loaded"):
        titles = {}
        existing_finals = set(studio.chapters.finals())
        with db.tx():
            for item in parsed:
                ch = item["ch"]
                titles[str(ch)] = item["title"]
                if ch in existing_finals:
                    continue
                paras = [{"scene": "s1", "text": t} for t in item["paragraphs"]]
                vid = studio.chapters.create(ch, paras, [{"id": "s1", "location": "", "characters": []}],
                                             actor="import", reason="manuscript")
                studio.chapters.set_current(ch, vid, final=True)
            db.put("ingest:titles", titles)
            db.put("ingest:chapters_loaded", True)

    # 2. 反推或重构思设定集（Bible）并注入第 0 章基底状态
    if not db.get("ingest:bible_done"):
        titles = db.get("ingest:titles") or {}
        bible_task = {"n_chapters": studio.n}
        if K > 0:
            bible_task["manuscript_digest"] = _manuscript_digest(studio, K, titles)
        if outline_text:
            bible_task["outline_material"] = outline_text[:8000]
        if K > 0 and outline_text:
            bible_task["conflict_rule"] = "当 outline_material 与 manuscript_digest 冲突时，一律以 manuscript_digest 已写正文事实为准"
        if prompt.strip():
            bible_task["author_prompt"] = prompt.strip()
        bible = await run_worker(studio, BIBLE, bible_task, task_id="import-bible")
        with db.tx():
            studio._save_plan("bible", 0, bible, approved=1)
            apply_bible(studio, bible)
            db.put("ingest:bible_done", True)

    # 3. 冷热分层抽取前文 Canon 增量、备注与十章卷宗摘要（带游标断点续传）
    if K > 0:
        upto = int(db.get("ingest:extracted_upto") or 0)
        cold_end = max(0, K - HOT_WINDOW) if K > COLD_THRESHOLD else 0
        while upto < cold_end:
            batch = list(range(upto + 1, min(cold_end, upto + BATCH_SIZE) + 1))
            await extract_cold_batch(studio, batch)
            upto = batch[-1]
            db.put("ingest:extracted_upto", upto)
        for ch in range(max(upto + 1, cold_end + 1), K + 1):
            vid = studio.chapters.current(ch)
            res = await ex.extract(studio, ch, vid)
            ex.apply(studio, ch, vid, res)
            upto = ch
            db.put("ingest:extracted_upto", upto)
        with db.tx():
            _reconcile_manuscript_threads(studio, K)
        await ensure_arc_summaries(studio, K + 1)

        # 4. 蒸馏原稿文风档案、角色口吻卡与金句范例库（若同时指定了外部文风卡则融合或切换）
        if not db.get("ingest:style_done"):
            await distill_style(studio, K, extra_hint=prompt)
            if style_asset_id:
                await mount_style_asset(studio, style_asset_id, blend=blend_style)
            db.put("ingest:style_done", True)
    elif style_asset_id and not db.get("ingest:style_done"):
        await mount_style_asset(studio, style_asset_id, blend=False, derive_voices=True)
        db.put("ingest:style_done", True)

    # 5. 生成后续续写粗纲（K+1..N）或全书重构思粗纲（1..N）
    if not db.get("ingest:outline_done"):
        if K > 0:
            await build_continuation_outline(studio, K, outline_material=outline_text, prompt=prompt)
        else:
            out_task = {"bible": studio.plan("bible"), "from_ch": 1, "n_chapters": studio.n,
                        "outline_material": outline_text[:8000]}
            if prompt.strip():
                out_task["author_prompt"] = prompt.strip()
            if craft := format_architect_style(studio):
                out_task["style_craft"] = craft
            out = await run_worker(studio, OUTLINE, out_task, task_id="import-outline")
            studio._save_plan("outline", 0, out, approved=0)
        db.put("ingest:outline_done", True)

    # 6. 汇总进入 AWAIT_ONBOARD 统一接管审阅门禁
    start_ch = K + 1 if K > 0 else 1
    onboard = {
        "mode": mode,
        "written_ch": K,
        "start_ch": start_ch,
        "n_chapters": studio.n,
        "outline_material": outline_text[:8000],
        "prompt": prompt.strip(),
        "style_asset_id": style_asset_id,
        "blend_style": blend_style if style_asset_id and K > 0 else False,
    }
    note = (f"已导入前 {K} 章残稿并完成设定还原、文风蒸馏与第 {start_ch}–{studio.n} 章续写规划，请审阅确认"
            if K > 0 else f"已根据提纲完成设定集与第 1–{studio.n} 章粗纲构思，请审阅确认")
    with db.tx():
        db.put("onboard", onboard)
        db.put("onboard_approved", False)
        db.put("idea", prompt.strip() or outline_text[:200] or f"续写《{(studio.plan('bible') or {}).get('title', '')}》")
        studio._set("AWAIT_ONBOARD", ch=K, round=0, version=None, note=note)
    return onboard
