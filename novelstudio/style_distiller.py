"""三通道文风蒸馏引擎与 200 字试写沙盒：
- 通道 A（知名作家）：熟知度自检 → 去玩梗骨相提炼 + 目标统计指标 + 脱敏示范段；
- 通道 B（本地长篇语料）：兼容 .txt / .md / .epub → 首中后段 5 类场景密度分层抽样（80–150 段）→ 批量专名脱敏 → 云端 Embedding 建库；
- 通道 C（联网搜索与网页读取）：Tavily/博查公开书评试读搜索 + 指定公开 URL 正文抓取（遇付费墙/反爬严格止步并提示补充样章）；
- 试写沙盒：输入一句话场景，结合动态 RAG 锚点试写约 200 字正文并回显实测硬指标。
"""
from html.parser import HTMLParser
import json
import os
from pathlib import Path, PurePosixPath
import re
import xml.etree.ElementTree as ET
import zipfile

from .ingest import CHAPTER_HEAD_RE, MD_H2_RE, parse_manuscript, read_text_auto
from .llmio import ask_json
from .style import ACTION_RE, ATMOS_RE, QUOTE_RE, analyze_metrics
from .style_library import StyleLibrary

INNER_RE = re.compile(r"(?:心想|念头|意识到|明白|沉默|荒谬|恍惚|记忆|秘密|怀疑|错觉|良久|或许|偏偏)")
HOOK_RE = re.compile(r"(?:忽然|骤然|却没|不料|直到|背后|阴影里|停在|只剩|竟然|死死|戛然|来不及)")
NOISE_RE = re.compile(r"(?:求月票|求推荐票|感谢.*打赏|本章完|未完待续|加更规则|书友群|版权所有|最新章节|手机阅读)")

AUTHOR_CHECK_SYSTEM = """[task:author_check]
你是文学与网文语料顾问。请客观评估你对用户指定的作家（及代表作/时期）真实文笔风格的熟知程度。
切勿强行编造不熟悉的近期新晋网文作者或冷门作品。只输出 JSON：
{
  "known": true,
  "confidence": "high|medium|low",
  "representative_works": ["代表作1", "代表作2"],
  "style_summary": "一句话概括该作家/时期的真实标志性文风特征（若不熟填原因）"
}"""

AUTHOR_DISTILL_SYSTEM = """[task:author_distill]
你是顶尖文学编辑与文体学家，负责将指定知名作家的写作风格蒸馏为结构化「双层文风卡」。
严格要求：
1. 拒绝脸谱化玩梗与表面口头禅（例如模仿鲁迅严禁照搬“两棵枣树”，模仿江南严禁出现“小怪兽/绘梨衣”等原著专名），要把其标志性专名、烂梗与常见网文套话一起列入 banned_words；
2. 同时提炼给 Writer 的「行文层」（narrative_voice / pacing_habit / dialogue_archetypes）和给 Story Architect 的「章法结构层」（structural_craft）；
3. 在 exemplars 中围绕通用中性场景（严禁出现任何原著人名、地名、功法名）亲笔示范 4 段神似其骨相的锚点片段，覆盖 dialogue / action / atmosphere / hook。
只输出 JSON：
{
  "tags": ["风格标签1", "风格标签2", "风格标签3"],
  "metrics": {
    "pov": "third|first",
    "quote_style": "“”|「」",
    "avg_para_chars": 65.0,
    "short_para_ratio": 0.35,
    "long_para_ratio": 0.10,
    "dialogue_ratio": 0.35,
    "avg_sent_chars": 19.5
  },
  "narrative_voice": "用词冷暖、修辞偏好、感官细节与叙述腔调（140字内）",
  "pacing_habit": "句段长短呼吸感、留白与快慢切换方式（110字内）",
  "structural_craft": "场面切入角度、多线/单线推进习惯、悬念铺垫与章末钩子技法（120字内，供粗纲与细纲规划使用）",
  "dialogue_archetypes": "台词总体调性，以及主角、对手、长辈/上位者三类常见原型的说话方式（120字内）",
  "banned_words": ["违背该文风的套话或需屏蔽的原著专名/烂梗，4-8个词"],
  "exemplars": [
    {"kind": "dialogue|action|atmosphere|hook", "text": "不含任何原著专名的100-220字高还原示范段"}
  ]
}"""

CORPUS_DISTILL_SYSTEM = """[task:corpus_distill]
你是资深文学编辑，负责根据真实小说的全书代码统计硬指标与分层脱敏片段，提炼可跨书复用的「双层文风卡」。
只输出 JSON：
{
  "tags": ["风格标签1", "风格标签2", "风格标签3", "风格标签4"],
  "narrative_voice": "叙述腔调画像（用词冷暖、克制或浓烈、感官意象与修辞密度，140字内）",
  "pacing_habit": "段落呼吸与句式节奏（对话与动作穿插方式、短段顿挫规律，110字内）",
  "structural_craft": "叙事章法与节拍特征（开场切入法、冲突蓄势节奏、章末留白或悬念钩子习惯，120字内）",
  "dialogue_archetypes": "角色台词母版（台词长短、潜台词密度、典型主角与配角说话口吻特征，120字内）",
  "banned_words": ["明显违背该作品质感的违和词或低质套话，3-8个词"]
}"""

DEIDENTIFY_SYSTEM = """[task:style_deidentify]
你是小说文本脱敏编辑。请将下面编号片段中的「原著专有人名、地名、门派组织名、独有功法/道具专名」替换为自然中性的通用代称（如：青年、少女、老者、甲、乙、那人、关城、古殿、长刀、内息等）。
硬性铁律：
1. 除替换专有名词外，100% 保留原句的句式长短、标点符号、分段换行、动词力度、形容词质感与语气助词，绝不可缩写或改写成摘要！
2. 顺便提取本批片段中被替换掉的 0-4 个最具原著辨识度的专有名词放入 source_terms（供后续防串味校验）。
只输出 JSON：
{
  "items": [{"idx": 0, "text": "脱敏后的原味片段"}],
  "source_terms": ["被剥离的原著专名"]
}"""

WEB_DISTILL_SYSTEM = """[task:web_distill]
你是文学文体分析师。下面是联网搜集到的某部作品/作者的公开试读节选与深度文风书评。
请综合这些真实材料蒸馏出结构化「双层文风卡」，并用脱敏中性人物/场景写出 3-4 段贴合其文风的示范锚点（严禁保留原著人名地名）。
只输出 JSON：
{
  "tags": ["风格标签1", "风格标签2", "风格标签3"],
  "metrics": {
    "pov": "third|first",
    "quote_style": "“”|「」",
    "avg_para_chars": 68.0,
    "short_para_ratio": 0.35,
    "long_para_ratio": 0.10,
    "dialogue_ratio": 0.35,
    "avg_sent_chars": 20.0
  },
  "narrative_voice": "",
  "pacing_habit": "",
  "structural_craft": "",
  "dialogue_archetypes": "",
  "banned_words": [],
  "exemplars": [{"kind": "dialogue|action|atmosphere|hook", "text": "不含原著专名的示范片段"}]
}"""

SANDBOX_SYSTEM = """[task:style_sandbox]
你是文风试写官。请严格按照给定的「目标文风卡」与「参考文风锚点」，围绕用户给出的一句话测试场景，试写一段 180–280 字的小说正文片段（包含至少一处细节/环境与一句人物台词或动作）。
要求：
1. 严格遵守目标文风卡的人称视角（POV）、引号制式、均段长与短段节奏，禁用一切 banned_words；
2. 严禁照抄参考锚点里的字面情节，只复刻其遣词冷暖、句式筋骨与呼吸顿挫；
3. 按自然段落分段返回。
只输出 JSON：{"paragraphs": ["第一段...", "第二段..."], "craft_note": "简述本段如何体现了该文风的句式与腔调（50字内）"}"""


class UnfamiliarAuthorError(ValueError):
    """模型对目标作家/作品语料不熟时抛出，前端据此引导用户切换至本地上传或联网提取。"""

    def __init__(self, author: str, reason: str, work: str = ""):
        self.author = author
        self.work = work
        self.reason = reason
        label = f"{author}（{work}）" if work else author
        super().__init__(
            f"预训练语料对「{label}」的具体行文细节熟知度不足（{reason}）。"
            f"为避免凭空臆造文风，请改用「本地语料 RAG 蒸馏」上传样章，或使用「联网搜索与网页蒸馏」读取公开试读。"
        )


class WebDistillInsufficientError(ValueError):
    """联网搜索或网页抓取遇付费墙/反爬或有效文本不足时抛出。"""

    def __init__(self, message: str, *, blocked_urls: list[str] | None = None):
        self.blocked_urls = blocked_urls or []
        super().__init__(message)


class _SimpleHTMLTextExtractor(HTMLParser):
    BLOCK_TAGS = {"p", "div", "section", "article", "li", "h1", "h2", "h3", "h4", "br", "blockquote", "tr"}
    SKIP_TAGS = {"script", "style", "nav", "header", "footer", "noscript", "svg", " head", "aside"}

    def __init__(self):
        super().__init__()
        self._skip_depth = 0
        self._buf: list[str] = []
        self.title: str = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in ("script", "style", "nav", "footer", "noscript", "svg", "aside"):
            self._skip_depth += 1
        elif t == "title":
            self._in_title = True
        elif t in self.BLOCK_TAGS and self._skip_depth == 0:
            self._buf.append("\n")

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("script", "style", "nav", "footer", "noscript", "svg", "aside") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif t == "title":
            self._in_title = False
        elif t in self.BLOCK_TAGS and self._skip_depth == 0:
            self._buf.append("\n")

    def handle_data(self, data):
        if self._in_title and not self.title:
            self.title = data.strip()[:80]
        elif self._skip_depth == 0:
            self._buf.append(data)

    def paragraphs(self) -> list[str]:
        raw = "".join(self._buf)
        out = []
        for ln in re.split(r"\r?\n+", raw):
            clean = re.sub(r"\s+", " ", ln.strip().lstrip("\u3000")).strip()
            if len(clean) >= 4 and not NOISE_RE.search(clean):
                out.append(clean)
        return out


def extract_html_paragraphs(html_text: str) -> tuple[str, list[str]]:
    parser = _SimpleHTMLTextExtractor()
    parser.feed(html_text or "")
    return parser.title, parser.paragraphs()


def parse_epub(path: str | Path) -> list[dict]:
    """纯标准库解析 .epub 电子书（按 OPF spine 阅读顺序提取章节标题与正文段落）。"""
    p = Path(path)
    if not p.exists():
        raise ValueError(f"找不到 EPUB 文件：{p}")
    chapters: list[dict] = []
    with zipfile.ZipFile(p, "r") as zf:
        names = set(zf.namelist())
        ordered_hrefs: list[str] = []
        if "META-INF/container.xml" in names:
            try:
                c_root = ET.fromstring(zf.read("META-INF/container.xml"))
                rf = c_root.find(".//{*}rootfile")
                opf_path = rf.attrib.get("full-path", "") if rf is not None else ""
                if opf_path and opf_path in names:
                    opf_dir = PurePosixPath(opf_path).parent
                    opf_root = ET.fromstring(zf.read(opf_path))
                    manifest = {}
                    for item in opf_root.findall(".//{*}manifest/{*}item"):
                        iid = item.attrib.get("id")
                        href = item.attrib.get("href")
                        media = item.attrib.get("media-type", "")
                        if iid and href and ("html" in media or href.lower().endswith((".xhtml", ".html", ".htm"))):
                            resolved = str((opf_dir / href).as_posix()).lstrip("./")
                            manifest[iid] = resolved
                    for itemref in opf_root.findall(".//{*}spine/{*}itemref"):
                        ref = itemref.attrib.get("idref", "")
                        if ref in manifest and manifest[ref] in names:
                            ordered_hrefs.append(manifest[ref])
            except ET.ParseError:
                ordered_hrefs = []

        if not ordered_hrefs:
            ordered_hrefs = sorted(
                n for n in names
                if n.lower().endswith((".xhtml", ".html", ".htm"))
                and "nav" not in n.lower() and "toc" not in n.lower()
            )

        for href in ordered_hrefs:
            raw_bytes = zf.read(href)
            decoded = None
            for enc in ("utf-8-sig", "utf-8", "gb18030"):
                try:
                    decoded = raw_bytes.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if not decoded:
                continue
            doc_title, paras = extract_html_paragraphs(decoded)
            if not paras:
                continue
            head = doc_title
            if paras and (CHAPTER_HEAD_RE.match(paras[0]) or MD_H2_RE.match(paras[0]) or len(paras[0]) <= 28):
                if not head:
                    head = paras[0]
                if CHAPTER_HEAD_RE.match(paras[0]):
                    paras = paras[1:]
            body_chars = sum(len(x) for x in paras)
            if body_chars < 80:
                continue
            chapters.append({"ch": len(chapters) + 1, "title": head[:50], "paragraphs": paras})

    if not chapters:
        raise ValueError(f"未能从 EPUB 文件中提取到有效正文段落：{p.name}")
    return chapters


def parse_corpus(source_path: str | Path | None = None, *, raw_text: str = "") -> list[dict]:
    """统一读取本地 .txt / .md / .epub / 文件夹或直接粘贴的长文本，输出分章段落列表。"""
    if source_path:
        p = Path(source_path)
        if not p.exists():
            raise ValueError(f"找不到本地语料路径：{p}")
        if p.is_file() and p.suffix.lower() == ".epub":
            return parse_epub(p)
        return parse_manuscript(p)

    text = (raw_text or "").strip()
    if not text:
        raise ValueError("请上传本地小说文件（.txt / .md / .epub）或粘贴代表性正文样章")
    lines = [ln.strip().lstrip("\u3000").strip() for ln in re.split(r"\r?\n+", text)]
    paras = [ln for ln in lines if ln and not NOISE_RE.search(ln)]
    if not paras:
        raise ValueError("语料内容为空")
    # 构造伪分章以支持首/中/后分层采样
    chapters, buf, size = [], [], 0
    for p in paras:
        if CHAPTER_HEAD_RE.match(p) and buf:
            chapters.append({"ch": len(chapters) + 1, "title": p[:40], "paragraphs": buf})
            buf, size = [], 0
            continue
        buf.append(p)
        size += len(p)
        if size >= 2800:
            chapters.append({"ch": len(chapters) + 1, "title": "", "paragraphs": buf})
            buf, size = [], 0
    if buf:
        chapters.append({"ch": len(chapters) + 1, "title": "", "paragraphs": buf})
    return chapters


def classify_scene_snippet(text: str, *, is_chapter_tail: bool = False) -> str:
    if is_chapter_tail and (HOOK_RE.search(text) or text.rstrip().endswith(("？", "……", "——"))):
        return "hook"
    q_hits = len(QUOTE_RE.findall(text)) + sum(text.count(q) for q in ("“", "「")) // 2
    act_hits = len(ACTION_RE.findall(text))
    atm_hits = len(ATMOS_RE.findall(text))
    in_hits = len(INNER_RE.findall(text))
    if q_hits >= 2 or (q_hits >= 1 and len(text) <= 160):
        return "dialogue"
    if act_hits >= 3:
        return "action"
    if in_hits >= 2 and atm_hits <= 2:
        return "inner_monologue"
    if atm_hits >= 2:
        return "atmosphere"
    if is_chapter_tail:
        return "hook"
    return "action" if act_hits >= 1 else "inner_monologue" if in_hits >= 1 else "atmosphere"


def sample_style_chunks(chapters: list[dict], *, target_count: int = 100) -> list[dict]:
    """在百万字全书的首/中/后三段按 5 类场景密度分层抽样 80–150 个高代表性片段。"""
    if not chapters:
        return []
    total_ch = len(chapters)
    # 若章数极多（如上千章网文），先在首 25%、中 50%、尾 25% 均匀抽取最多 90 个采样章扫描，保证毫秒级完成
    if total_ch > 90:
        c1 = max(1, int(total_ch * 0.25))
        c2 = max(c1 + 1, int(total_ch * 0.75))
        zones = [
            chapters[:c1][::max(1, c1 // 25)],
            chapters[c1:c2][::max(1, (c2 - c1) // 40)],
            chapters[c2:][::max(1, (total_ch - c2) // 25)],
        ]
        scan_chs = [ch for z in zones for ch in z]
    else:
        scan_chs = chapters

    buckets: dict[str, list[tuple[float, dict]]] = {
        "dialogue": [], "action": [], "atmosphere": [], "inner_monologue": [], "hook": []
    }
    for item in scan_chs:
        ch_no = item["ch"]
        ps = [p.strip() for p in item.get("paragraphs", []) if p and p.strip() and not NOISE_RE.search(p)]
        if not ps:
            continue
        i = 0
        while i < len(ps):
            buf = [ps[i]]
            j = i + 1
            while j < len(ps) and sum(len(x) for x in buf) < 105 and sum(len(x) for x in buf) + len(ps[j]) <= 270:
                buf.append(ps[j])
                j += 1
            snippet = "\n".join(buf)
            if 55 <= len(snippet) <= 320:
                is_tail = j >= len(ps) - 1
                kind = classify_scene_snippet(snippet, is_chapter_tail=is_tail)
                # 质感启发式打分：适中长度 + 标点节奏丰富 + 场景特征鲜明
                punct_variety = len(set(re.findall(r"[，。！？；：—…“”「」]", snippet)))
                feature_hits = (len(ACTION_RE.findall(snippet)) + len(ATMOS_RE.findall(snippet))
                                + len(INNER_RE.findall(snippet)) + (3 if is_tail else 0))
                score = punct_variety * 1.2 + min(8, feature_hits) + (1.5 if 90 <= len(snippet) <= 240 else 0.0)
                buckets[kind].append((score, {"scene_kind": kind, "chapter_hint": ch_no, "text": snippet}))
            i = j

    # 每个桶内按分数与章节跨度去重交错挑选
    per_bucket = max(4, target_count // 5)
    selected: list[dict] = []
    seen_texts: list[str] = []

    for kind in ("dialogue", "action", "atmosphere", "inner_monologue", "hook"):
        ranked = sorted(buckets[kind], key=lambda x: -x[0])
        picked_for_kind = 0
        for _, cand in ranked:
            if picked_for_kind >= per_bucket * 2:
                break
            t = cand["text"]
            if any(t in prev or prev in t for prev in seen_texts):
                continue
            seen_texts.append(t)
            selected.append(cand)
            picked_for_kind += 1
            if picked_for_kind >= per_bucket:
                break

    # 若某些桶不足目标配额，从剩余高分候选补齐至 target_count
    if len(selected) < target_count:
        rest = sorted([x for v in buckets.values() for x in v], key=lambda x: -x[0])
        for _, cand in rest:
            if len(selected) >= target_count:
                break
            t = cand["text"]
            if any(t in prev or prev in t for prev in seen_texts):
                continue
            seen_texts.append(t)
            selected.append(cand)

    # 若短样本（如几百字粘贴样章）连 55 字窗口都极少，做一次宽松兜底
    if not selected:
        all_p = [p.strip() for c in chapters for p in c.get("paragraphs", []) if len(p.strip()) >= 18]
        for idx, p in enumerate(all_p[:target_count]):
            selected.append({
                "scene_kind": classify_scene_snippet(p, is_chapter_tail=(idx == len(all_p) - 1)),
                "chapter_hint": 1,
                "text": p[:300],
            })
    return selected[:target_count]


async def deidentify_chunks(llm, chunks: list[dict], *, known_terms: list[str] | None = None,
                            batch_size: int = 18) -> tuple[list[dict], list[str]]:
    """批量将原著片段中的专有人名/地名/功法名脱敏为通用指代，同时收集被剥离的原著专名。"""
    if not chunks:
        return [], []
    cleaned_chunks: list[dict] = [dict(c) for c in chunks]
    discovered_terms: list[str] = list(known_terms or [])

    # 先按已知实体名（若有）做确定性预脱敏
    if known_terms:
        ordered_terms = sorted({t.strip() for t in known_terms if len(t.strip()) >= 2}, key=len, reverse=True)
        for c in cleaned_chunks:
            txt = c["text"]
            for idx, term in enumerate(ordered_terms):
                placeholder = ("某甲", "某乙", "某丙", "那人", "某处")[(idx) % 5]
                txt = txt.replace(term, placeholder)
            c["text"] = txt

    for start in range(0, len(cleaned_chunks), batch_size):
        batch = cleaned_chunks[start: start + batch_size]
        payload = [{"idx": i, "text": item["text"]} for i, item in enumerate(batch)]
        res = await ask_json(
            llm,
            DEIDENTIFY_SYSTEM,
            f"请脱敏以下 {len(batch)} 段小说文本：\n{json.dumps(payload, ensure_ascii=False)}",
            purpose="style_deidentify",
        )
        by_idx = {
            int(it["idx"]): (it.get("text") or "").strip()
            for it in (res.get("items") or [])
            if isinstance(it, dict) and "idx" in it
        }
        for i, item in enumerate(batch):
            if by_idx.get(i):
                item["text"] = by_idx[i]
        for term in res.get("source_terms") or []:
            if isinstance(term, str) and 2 <= len(term.strip()) <= 12 and term.strip() not in discovered_terms:
                discovered_terms.append(term.strip())

    return cleaned_chunks, discovered_terms[:12]


class WebStyleFetcher:
    """联网搜索（Tavily / 博查 API）与公开网页正文提取器（严格遵守付费墙与反爬验证边界）。"""

    PAYWALL_MARKERS = (
        "本章为VIP章节", "订阅本章", "请先登录后阅读", "付费章节", "购买本章",
        "verify you are human", "cf-turnstile", "g-recaptcha", "hcaptcha", "安全验证", "人机验证",
    )

    def __init__(self, *, search_api_key: str | None = None, search_provider: str | None = None, timeout: float = 15.0):
        self._api_key = search_api_key
        self._provider = search_provider
        self.timeout = timeout

    def _search_config(self) -> tuple[str, str]:
        from dotenv import load_dotenv
        load_dotenv()
        key = self._api_key or os.environ.get("SEARCH_API_KEY") or ""
        provider = (self._provider or os.environ.get("SEARCH_PROVIDER") or "tavily").lower()
        return provider, key

    async def search(self, query: str) -> list[dict]:
        provider, key = self._search_config()
        if not key or not query.strip():
            return []
        import httpx
        q = f"{query.strip()} 小说 文风 写作风格 书评 试读摘录"
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            if provider == "bocha":
                url = os.environ.get("SEARCH_BASE_URL") or "https://api.bochaai.com/v1/web-search"
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json={"query": q, "summary": True, "count": 6},
                )
                resp.raise_for_status()
                data = resp.json()
                pages = (((data.get("data") or {}).get("webPages") or {}).get("value")) or []
                return [{"title": p.get("name", ""), "url": p.get("url", ""),
                         "snippet": p.get("summary") or p.get("snippet") or ""} for p in pages]

            url = os.environ.get("SEARCH_BASE_URL") or "https://api.tavily.com/search"
            resp = await client.post(
                url,
                json={"api_key": key, "query": q, "search_depth": "advanced", "max_results": 6},
            )
            resp.raise_for_status()
            data = resp.json()
            return [{"title": r.get("title", ""), "url": r.get("url", ""),
                     "snippet": r.get("content") or ""} for r in (data.get("results") or [])]

    async def fetch_public_url(self, url: str) -> dict:
        import httpx
        headers = {"User-Agent": "Mozilla/5.0 (compatible; NovelStudioStyleReader/1.0)"}
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True, headers=headers) as client:
            resp = await client.get(url)
            if resp.status_code in (401, 402, 403, 429, 451):
                return {"url": url, "blocked": True, "reason": f"HTTP {resp.status_code} 访问受限或反爬拦截", "paragraphs": []}
            html = resp.text or ""
            lower_html = html.lower()
            if any(m.lower() in lower_html for m in self.PAYWALL_MARKERS) and len(html) < 25_000:
                return {"url": url, "blocked": True, "reason": "检测到 VIP 付费墙、登录限制或人机验证", "paragraphs": []}
            title, paras = extract_html_paragraphs(html)
            if sum(len(p) for p in paras) < 120:
                return {"url": url, "blocked": True, "reason": "页面正文过短或由动态脚本加密渲染", "paragraphs": []}
            return {"url": url, "blocked": False, "title": title, "paragraphs": paras}


class FakeWebFetcher:
    """单元测试专用离线网页与搜索桩。"""

    def __init__(self, search_results: list[dict] | None = None, pages: dict[str, dict] | None = None):
        self.search_results = search_results if search_results is not None else []
        self.pages = pages or {}

    async def search(self, query: str) -> list[dict]:
        return list(self.search_results)

    async def fetch_public_url(self, url: str) -> dict:
        if url in self.pages:
            return self.pages[url]
        return {"url": url, "blocked": True, "reason": "未注册的测试 URL", "paragraphs": []}


def _normalize_card_metrics(raw_metrics: dict | None, fallback_paras: list[str] | None = None) -> dict:
    computed = analyze_metrics(fallback_paras or [])
    m = raw_metrics or {}
    return {
        "pov": m.get("pov") if m.get("pov") in ("first", "third") else computed["pov"],
        "quote_style": m.get("quote_style") if m.get("quote_style") in ("“”", "「」") else computed["quote_style"],
        "avg_para_chars": round(float(m.get("avg_para_chars") or computed["avg_para_chars"]), 1),
        "short_para_ratio": round(float(m.get("short_para_ratio") if m.get("short_para_ratio") is not None
                                        else computed["short_para_ratio"]), 2),
        "long_para_ratio": round(float(m.get("long_para_ratio") if m.get("long_para_ratio") is not None
                                       else computed["long_para_ratio"]), 2),
        "dialogue_ratio": round(float(m.get("dialogue_ratio") if m.get("dialogue_ratio") is not None
                                      else computed["dialogue_ratio"]), 2),
        "avg_sent_chars": round(float(m.get("avg_sent_chars") or computed["avg_sent_chars"]), 1),
    }


async def distill_famous_author(lib: StyleLibrary, llm, *, author: str, work: str = "",
                                extra_hint: str = "", card_name: str = "") -> dict:
    """通道 A：知名作家（+ 可选代表作/时期）熟知度自检与骨相蒸馏入库。"""
    author = (author or "").strip()
    work = (work or "").strip()
    if not author:
        raise ValueError("请输入要蒸馏模仿的作家姓名（如：江南、当年明月、鲁迅、东野圭吾）")

    target_desc = f"{author}（代表作/时期：{work}）" if work else author
    check = await ask_json(llm, AUTHOR_CHECK_SYSTEM, f"目标作家与时期：{target_desc}", purpose="author_check")
    known = bool(check.get("known"))
    conf = (check.get("confidence") or "low").lower()
    if not known or conf == "low":
        raise UnfamiliarAuthorError(author, check.get("style_summary") or "模型训练语料缺少该作者可靠代表作", work=work)

    prompt_lines = [
        f"目标作家：{author}",
        f"指定代表作/时期：{work or '综合代表期（' + '、'.join((check.get('representative_works') or [])[:3]) + '）'}",
        f"核心风格锚定：{check.get('style_summary') or ''}",
    ]
    if extra_hint.strip():
        prompt_lines.append(f"用户补充偏好：{extra_hint.strip()}")

    raw = await ask_json(llm, AUTHOR_DISTILL_SYSTEM, "\n".join(prompt_lines), purpose="author_distill")
    raw_exs = [
        {"kind": e.get("kind") if e.get("kind") in ("dialogue", "action", "atmosphere", "inner_monologue", "hook") else "atmosphere",
         "ch": 0, "text": (e.get("text") or "").strip()}
        for e in (raw.get("exemplars") or []) if isinstance(e, dict) and (e.get("text") or "").strip()
    ]
    ex_paras = [p for e in raw_exs for p in e["text"].splitlines() if p.strip()]
    card = {
        "metrics": _normalize_card_metrics(raw.get("metrics"), ex_paras),
        "narrative_voice": (raw.get("narrative_voice") or "").strip()[:320],
        "pacing_habit": (raw.get("pacing_habit") or "").strip()[:260],
        "structural_craft": (raw.get("structural_craft") or "").strip()[:300],
        "dialogue_archetypes": (raw.get("dialogue_archetypes") or "").strip()[:300],
        "character_voices": [],
        "banned_words": [w.strip() for w in (raw.get("banned_words") or []) if isinstance(w, str) and w.strip()][:12],
        "exemplars": raw_exs[:6],
    }
    final_name = card_name.strip() or (f"{author} · 《{work.strip('《》')}》风" if work else f"{author} · 经典文风卡")
    tags = [t.strip() for t in (raw.get("tags") or []) if isinstance(t, str) and t.strip()][:6]
    return lib.save_asset(
        name=final_name,
        source_kind="author",
        source_ref=target_desc,
        tags=tags,
        card=card,
    )


async def distill_local_corpus(lib: StyleLibrary, llm, *, source_path: str | Path | None = None,
                               raw_text: str = "", title: str = "", extra_hint: str = "",
                               max_chunks: int = 100) -> dict:
    """通道 B：本地长篇语料（.txt / .md / .epub / 粘贴样章）分层抽样、脱敏与云端 Embedding 向量建库。"""
    chapters = parse_corpus(source_path, raw_text=raw_text)
    all_paras = [p for c in chapters for p in c["paragraphs"] if p.strip()]
    metrics = analyze_metrics(all_paras)

    sampled = sample_style_chunks(chapters, target_count=max(12, min(150, max_chunks)))
    clean_chunks, stripped_terms = await deidentify_chunks(llm, sampled)

    # 先校验并生成全量片段的云端 Embedding 向量（确保 EMBED_* 可正常连通）
    vectors = await lib.embedder.embed([c["text"] for c in clean_chunks])
    for chunk, vec in zip(clean_chunks, vectors):
        chunk["embedding"] = vec

    # 为全局文风卡挑选覆盖 5 类场景的代表性样本供 LLM 总结双层文风规则
    preview_blocks = []
    seen_k: dict[str, int] = {}
    for c in clean_chunks:
        k = c["scene_kind"]
        if seen_k.get(k, 0) < 2 and len(preview_blocks) < 10:
            seen_k[k] = seen_k.get(k, 0) + 1
            preview_blocks.append(f"【{k}·第{c['chapter_hint']}章】\n{c['text']}")

    prompt = "\n\n".join([
        f"## 全书客观统计指标（共 {len(chapters)} 章、{len(all_paras)} 段）\n{json.dumps(metrics, ensure_ascii=False)}",
        "## 分层抽样脱敏代表片段\n" + "\n\n".join(preview_blocks),
        *( [f"## 用户补充说明\n{extra_hint.strip()}"] if extra_hint.strip() else [] ),
    ])
    raw = await ask_json(llm, CORPUS_DISTILL_SYSTEM, prompt, purpose="corpus_distill")

    # 合并 LLM 给出的违和套话与脱敏剥离出的原著高频专名（双重防串味）
    banned = list(dict.fromkeys([
        *[w.strip() for w in (raw.get("banned_words") or []) if isinstance(w, str) and len(w.strip()) >= 2],
        *[t for t in stripped_terms if len(t) >= 2],
    ]))[:12]

    # 静态兜底 exemplars 取前 6 段多场景片段，写作期则会优先走 style_chunks 向量动态检索
    static_exs = [{"kind": c["scene_kind"], "ch": c["chapter_hint"], "text": c["text"]} for c in clean_chunks[:6]]
    card = {
        "metrics": metrics,
        "narrative_voice": (raw.get("narrative_voice") or "贴合参考语料的叙事冷暖与修辞质感").strip()[:320],
        "pacing_habit": (raw.get("pacing_habit") or "贴合参考语料的句段呼吸感").strip()[:260],
        "structural_craft": (raw.get("structural_craft") or "按参考语料的场面切入与章末钩子组织节拍").strip()[:300],
        "dialogue_archetypes": (raw.get("dialogue_archetypes") or "自然贴合人物身份与潜台词张力").strip()[:300],
        "character_voices": [],
        "banned_words": banned,
        "exemplars": static_exs,
    }
    inferred_title = title.strip() or (Path(source_path).stem if source_path else "本地语料蒸馏风")
    tags = [t.strip() for t in (raw.get("tags") or []) if isinstance(t, str) and t.strip()][:6]
    return lib.save_asset(
        name=inferred_title,
        source_kind="local_rag",
        source_ref=str(Path(source_path).name) if source_path else f"粘贴样章（{len(all_paras)}段）",
        tags=tags,
        card=card,
        chunks=clean_chunks,
    )


async def distill_web_source(lib: StyleLibrary, llm, *, query: str = "", urls: list[str] | None = None,
                             extra_hint: str = "", card_name: str = "", web_fetcher=None) -> dict:
    """通道 C：联网搜索公开书评/试读摘录 + 指定公开 URL 正文提取蒸馏。"""
    query = (query or "").strip()
    clean_urls = [u.strip() for u in (urls or []) if isinstance(u, str) and u.strip()]
    if not query and not clean_urls:
        raise ValueError("请输入要搜索的新书/作者关键词，或提供至少一个公开可读的样章 URL")

    fetcher = web_fetcher or WebStyleFetcher()
    search_hits = await fetcher.search(query) if query else []
    fetched_pages = []
    blocked_urls = []
    for u in clean_urls[:8]:
        page = await fetcher.fetch_public_url(u)
        if page.get("blocked"):
            blocked_urls.append(f"{u}（{page.get('reason', '受限')}）")
        else:
            fetched_pages.append(page)

    url_paras = [p for pg in fetched_pages for p in pg.get("paragraphs", [])]
    search_blob = "\n\n".join(
        f"- 【{h.get('title', '')}】{h.get('snippet', '')}" for h in search_hits if h.get("snippet")
    )

    if len(url_paras) < 4 and len(search_blob) < 120:
        detail = f"（受限链接：{'; '.join(blocked_urls)}）" if blocked_urls else ""
        if query and not search_hits and not clean_urls:
            raise WebDistillInsufficientError(
                f"未配置联网搜索 API（请在 .env 设置 SEARCH_API_KEY，如 Tavily 或博查）且未提供公开 URL。"
                f"你可以直接粘贴几个公开免费试读章链接，或切换至「本地语料 RAG 蒸馏」上传样章。",
                blocked_urls=blocked_urls,
            )
        raise WebDistillInsufficientError(
            f"联网未能获取足够的有效公开正文或文风解析{detail}。"
            f"目标站点可能存在 VIP 付费墙或反爬保护，请复制几章免费样章走「本地语料/粘贴蒸馏」通道。",
            blocked_urls=blocked_urls,
        )

    # 若公开 URL 抓到了充沛的正文段落（≥ 15 段）且已配好 Embedder，直接升级走脱敏 + Embedding RAG 建库！
    indexed_chunks: list[dict] | None = None
    stripped_terms: list[str] = []
    if len(url_paras) >= 15 and lib.embedder.is_configured():
        pseudo_chs = parse_corpus(raw_text="\n\n".join(url_paras))
        sampled = sample_style_chunks(pseudo_chs, target_count=min(60, max(12, len(url_paras))))
        clean_chunks, stripped_terms = await deidentify_chunks(llm, sampled)
        vecs = await lib.embedder.embed([c["text"] for c in clean_chunks])
        for c, v in zip(clean_chunks, vecs):
            c["embedding"] = v
        indexed_chunks = clean_chunks

    excerpts_preview = "\n".join(url_paras[:25])[:4500]
    prompt_parts = []
    if query:
        prompt_parts.append(f"## 目标作品/作者\n{query}")
    if search_blob:
        prompt_parts.append(f"## 联网公开书评与试读摘要\n{search_blob[:4000]}")
    if excerpts_preview:
        prompt_parts.append(f"## 公开网页提取正文样本\n{excerpts_preview}")
    if extra_hint.strip():
        prompt_parts.append(f"## 用户补充要求\n{extra_hint.strip()}")

    raw = await ask_json(llm, WEB_DISTILL_SYSTEM, "\n\n".join(prompt_parts), purpose="web_distill")
    raw_exs = (
        [{"kind": c["scene_kind"], "ch": c["chapter_hint"], "text": c["text"]} for c in indexed_chunks[:6]]
        if indexed_chunks
        else [{"kind": e.get("kind") or "atmosphere", "ch": 0, "text": (e.get("text") or "").strip()}
              for e in (raw.get("exemplars") or []) if isinstance(e, dict) and (e.get("text") or "").strip()]
    )
    metric_basis = url_paras if len(url_paras) >= 6 else [p for e in raw_exs for p in e["text"].splitlines() if p.strip()]
    banned = list(dict.fromkeys([
        *[w.strip() for w in (raw.get("banned_words") or []) if isinstance(w, str) and w.strip()],
        *stripped_terms,
    ]))[:12]

    card = {
        "metrics": _normalize_card_metrics(raw.get("metrics"), metric_basis),
        "narrative_voice": (raw.get("narrative_voice") or "").strip()[:320],
        "pacing_habit": (raw.get("pacing_habit") or "").strip()[:260],
        "structural_craft": (raw.get("structural_craft") or "").strip()[:300],
        "dialogue_archetypes": (raw.get("dialogue_archetypes") or "").strip()[:300],
        "character_voices": [],
        "banned_words": banned,
        "exemplars": raw_exs[:6],
    }
    label = card_name.strip() or (f"{query} · 联网蒸馏风" if query else (fetched_pages[0].get("title") or "网页蒸馏文风卡")[:28])
    ref_parts = ([query] if query else []) + [p["url"] for p in fetched_pages[:2]]
    tags = [t.strip() for t in (raw.get("tags") or []) if isinstance(t, str) and t.strip()][:6]
    asset = lib.save_asset(
        name=label,
        source_kind="web",
        source_ref=" | ".join(ref_parts)[:160],
        tags=tags,
        card=card,
        chunks=indexed_chunks,
    )
    if blocked_urls:
        asset["warnings"] = blocked_urls
    return asset


async def preview_style_sandbox(lib: StyleLibrary, llm, *, scene_prompt: str,
                                asset_id: str | None = None, card: dict | None = None) -> dict:
    """200 字试写沙盒：开书前对任意全局文风卡或单书文风档案做即时场景试写与指标回显。"""
    scene_prompt = (scene_prompt or "").strip() or "雨夜的旧驿站里，两名各怀心思的旅人围着火盆对坐试探。"
    target_card = card
    resolved_asset = None
    if asset_id:
        resolved_asset = lib.get_asset(asset_id)
        if not resolved_asset:
            raise ValueError(f"找不到文风卡：{asset_id}")
        target_card = resolved_asset["card"]
    if not target_card:
        raise ValueError("请提供要试写的文风卡 asset_id 或文风配置")

    aid = asset_id or target_card.get("asset_id")
    used_exs = list(target_card.get("exemplars") or [])[:2]
    if aid and (resolved_asset or lib.get_asset(aid) or {}).get("rag_enabled") and lib.embedder.is_configured():
        pref_kind = classify_scene_snippet(scene_prompt)
        dyn = await lib.retrieve_chunks(aid, scene_prompt, preferred_kinds=[pref_kind, "dialogue"], top_k=2)
        if dyn:
            used_exs = dyn

    m = target_card.get("metrics") or {}
    card_brief = {
        "pov": m.get("pov", "third"),
        "quote_style": m.get("quote_style", "“”"),
        "avg_para_chars": m.get("avg_para_chars", 68),
        "short_para_ratio": m.get("short_para_ratio", 0.35),
        "narrative_voice": target_card.get("narrative_voice", ""),
        "pacing_habit": target_card.get("pacing_habit", ""),
        "dialogue_archetypes": target_card.get("dialogue_archetypes", ""),
        "banned_words": target_card.get("banned_words", []),
    }
    ex_text = "\n\n".join(f"【{e.get('kind', 'sample')}】{e['text']}" for e in used_exs) or "（无）"
    res = await ask_json(
        llm,
        SANDBOX_SYSTEM,
        f"## 目标文风卡\n{json.dumps(card_brief, ensure_ascii=False, indent=2)}\n\n"
        f"## 参考文风锚点\n{ex_text}\n\n"
        f"## 测试场景\n{scene_prompt}",
        purpose="style_sandbox",
    )
    paras = [p.strip() for p in (res.get("paragraphs") or []) if isinstance(p, str) and p.strip()]
    if not paras and isinstance(res.get("text"), str):
        paras = [p.strip() for p in res["text"].splitlines() if p.strip()]
    text = "\n\n".join(paras)
    actual_metrics = analyze_metrics(paras)
    return {
        "scene_prompt": scene_prompt,
        "text": text,
        "paragraphs": paras,
        "craft_note": (res.get("craft_note") or "").strip(),
        "actual_metrics": actual_metrics,
        "target_metrics": m,
        "used_exemplars": used_exs,
    }
