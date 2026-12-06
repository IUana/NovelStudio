"""书架级全局「文风资产库」（styles.db）与云端 Embedding 向量检索层。

设计职责：
1. 在书架根目录（mgr.root / _style_library / styles.db）集中存储跨小说复用的文风卡（Style Asset）；
2. 开箱即用注入精选名家预设卡（江南《龙族》/《缥缈录》、当年明月、鲁迅、东野圭吾、古龙），严禁表面玩梗；
3. 对接 .env 中的 EMBED_*（兼容 OpenAI / 硅基流动 BGE 等 Embeddings 接口），管理本地/网页蒸馏的脱敏片段向量库，
   支持在写每章草稿前按细纲（ch_plan）场景类型与语义余弦相似度动态召回 Top-K 文风锚点。
"""
import hashlib
import json
import math
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from .db import DB

STYLE_LIBRARY_SCHEMA = """
CREATE TABLE IF NOT EXISTS style_assets(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  source_kind TEXT NOT NULL,
  source_ref TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '[]',
  card TEXT NOT NULL,
  chunk_count INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS style_chunks(
  id INTEGER PRIMARY KEY,
  asset_id TEXT NOT NULL,
  scene_kind TEXT NOT NULL,
  chapter_hint INTEGER NOT NULL DEFAULT 0,
  text TEXT NOT NULL,
  embedding TEXT NOT NULL DEFAULT '[]',
  meta TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_style_chunks_asset ON style_chunks(asset_id, scene_kind);
"""

SCENE_KINDS = ("dialogue", "action", "atmosphere", "inner_monologue", "hook")


class OpenAICompatEmbedder:
    """兼容 OpenAI /embeddings 协议的云端向量客户端（硅基流动 BAAI/bge-m3、OpenAI text-embedding-3-small 等）。

    优先读取 .env 中的 EMBED_API_KEY / EMBED_BASE_URL / EMBED_MODEL_ID。
    """

    def __init__(self, model: str | None = None, api_key: str | None = None, base_url: str | None = None,
                 *, batch_size: int = 32):
        self._model = model
        self._api_key = api_key
        self._base_url = base_url
        self.batch_size = batch_size
        self._client = None

    def is_configured(self) -> bool:
        from dotenv import load_dotenv
        load_dotenv()
        return bool(self._api_key or os.environ.get("EMBED_API_KEY"))

    def _ensure_client(self):
        if self._client is not None:
            return self._client, self.model_id
        from dotenv import load_dotenv
        load_dotenv()
        key = self._api_key or os.environ.get("EMBED_API_KEY")
        if not key:
            raise ValueError(
                "未配置 Embedding 向量服务：请在 .env 中设置 EMBED_API_KEY、EMBED_BASE_URL 与 EMBED_MODEL_ID"
                "（例如硅基流动 https://api.siliconflow.cn/v1 + BAAI/bge-m3，或 OpenAI Embeddings）"
            )
        base = self._base_url or os.environ.get("EMBED_BASE_URL") or "https://api.siliconflow.cn/v1"
        model = self._model or os.environ.get("EMBED_MODEL_ID") or "BAAI/bge-m3"
        from openai import AsyncOpenAI
        self._client = AsyncOpenAI(api_key=key, base_url=base)
        self.model_id = model
        return self._client, model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        client, model = self._ensure_client()
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = [t[:2000] if t else " " for t in texts[i: i + self.batch_size]]
            resp = await client.embeddings.create(model=model, input=batch)
            ordered = sorted(resp.data, key=lambda d: d.index)
            out.extend(list(item.embedding) for item in ordered)
        return out


@dataclass
class FakeEmbedder:
    """离线测试用确定性语义哈希向量器：对场景关键词与字符二元组生成归一化稠密向量，不联网。"""
    dim: int = 48
    calls: int = 0

    def is_configured(self) -> bool:
        return True

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        vecs: list[list[float]] = []
        topic_Lex = [
            ("dialogue", ("“", "「", "问道", "开口", "低声", "冷笑", "对话", "交谈", "试探", "争执")),
            ("action", ("刀", "剑", "拳", "冲", "劈", "闪", "激战", "搏杀", "拔刀", "突围", "动作", "出手")),
            ("atmosphere", ("雨", "雪", "夜", "雾", "冷", "风", "灯", "暮色", "环境", "氛围", "荒原")),
            ("inner_monologue", ("心想", "念头", "沉默", "荒谬", "孤独", "记忆", "心理", "独白", "怀疑")),
            ("hook", ("忽然", "背后", "却没料到", "戛然而止", "秘密", "悬念", "钩子", "反转", "真相")),
        ]
        for text in texts:
            v = [0.0] * self.dim
            t = text or ""
            for idx, (_, words) in enumerate(topic_Lex):
                hits = sum(t.count(w) for w in words)
                if hits:
                    v[idx] += hits * 2.5
            clean = re.sub(r"\s+", "", t)
            for j in range(max(0, len(clean) - 1)):
                bg = clean[j: j + 2]
                slot = 6 + (int(hashlib.md5(bg.encode("utf-8")).hexdigest()[:6], 16) % (self.dim - 6))
                v[slot] += 1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            vecs.append([round(x / norm, 6) for x in v])
        return vecs


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-9 or nb <= 1e-9:
        return 0.0
    return dot / (na * nb)


BUILTIN_PRESETS: list[dict] = [
    {
        "id": "preset_jiangnan_longzu",
        "name": "江南 · 《龙族》燃丧电影风",
        "source_kind": "preset",
        "source_ref": "江南（代表期：《龙族》）",
        "tags": ["第三人称", "电影镜头感", "少年孤独感", "热血反差", "日常贫嘴"],
        "card": {
            "metrics": {
                "pov": "third",
                "quote_style": "“”",
                "avg_para_chars": 78.0,
                "short_para_ratio": 0.34,
                "long_para_ratio": 0.14,
                "dialogue_ratio": 0.38,
                "avg_sent_chars": 21.0,
            },
            "narrative_voice": "极具画面感的电影蒙太奇笔触，擅长用现代器物细节、天气光影烘托盛大而孤独的少年心事；在自嘲吐槽与悲壮决绝之间瞬间切换，情绪饱满却落点具体。",
            "pacing_habit": "日常松弛吐槽段与高燃快切动作段强烈对比；大战前常压一段极安静的环境或回忆特写，随后短句连发拉满张力。",
            "structural_craft": "开场偏爱具体生活切片或反差小细节切入，不平铺直叙交代背景；中段用轻松对话掩护暗流危机；章末善用镜头拉远留白或突如其来的宿命感转折收束。",
            "dialogue_archetypes": "主角团常带点嘴硬自嘲与冷不丁的烂话，越到生死关头越说轻巧话；上位者或宿敌台词优雅克制、字字带压迫感，绝不喊口号式狠话。",
            "banned_words": ["恐怖如斯", "倒吸一口凉气", "邪魅一笑", "小怪兽", "绘梨衣", "卡塞尔"],
            "exemplars": [
                {
                    "kind": "atmosphere",
                    "ch": 0,
                    "text": "暴雨把整条长街浇得像一块发亮的生铁，霓虹灯牌在水洼里碎成红蓝两色的光斑。少年蹲在便利店屋檐下，看着最后一点烟火被潮气摁灭，忽然觉得自己像极了散场后被忘在座位底下的旧票根。",
                },
                {
                    "kind": "dialogue",
                    "ch": 0,
                    "text": "“喂，真不考虑现在跑路吗？对面看起来像是能把咱们连人带车一起拆成废铁的规格。”甲把吃剩的半截糖棍咬碎。\n“跑不掉的。”乙低头拧紧刀柄上的缠绳，声音轻得像在讨论晚饭，“那就只能看看，到底是谁先碎了。”",
                },
                {
                    "kind": "action",
                    "ch": 0,
                    "text": "风声骤然被切开。他没有后退，左靴踏碎积水的瞬间整个人贴着地面掠出，窄刃在雨幕里拉出一道极冷的白线，铁器交击的火星贴着鼻尖炸开。",
                },
            ],
        },
    },
    {
        "id": "preset_jiangnan_jiuzhou",
        "name": "江南 · 《九州缥缈录》苍凉史诗风",
        "source_kind": "preset",
        "source_ref": "江南（代表期：《九州缥缈录》）",
        "tags": ["第三人称", "古典苍凉", "英雄史诗", "沙场气韵"],
        "card": {
            "metrics": {
                "pov": "third",
                "quote_style": "“”",
                "avg_para_chars": 92.0,
                "short_para_ratio": 0.26,
                "long_para_ratio": 0.20,
                "dialogue_ratio": 0.30,
                "avg_sent_chars": 24.0,
            },
            "narrative_voice": "古典隽永而带旷野朔风之气，笔调苍凉悲悯；写王侯将相亦如写风雪旅人，重旌旗、铁甲、残阳、烈酒等粗粝质感，抒情内敛如古歌。",
            "pacing_habit": "长镜头俯瞰山河大势与近景人物眉眼交替推进，关键决断处往往只用一两句极简短段定音。",
            "structural_craft": "多用天地风物或旧日誓言起兴，把个人抉择嵌进大势倾轧之中；高潮战局不写繁琐招式升级，而重士气、孤勇与无可挽回的代价。",
            "dialogue_archetypes": "台词半白半古而无酸腐文言，句式短促有金石声；少年意气与老将暮气分明，点到即止。",
            "banned_words": ["铁甲依然在", "阿苏勒", "姬野", "恐怖如斯", "系统提示", "装逼"],
            "exemplars": [
                {
                    "kind": "atmosphere",
                    "ch": 0,
                    "text": "北风卷着碎雪掠过干涸的河床，残破的玄色旌旗在暮色里猎猎作响。远处的关城像一头伏在荒原尽头的巨兽，城头上没有灯火，只有寒鸦起落。",
                },
                {
                    "kind": "dialogue",
                    "ch": 0,
                    "text": "“这一去，身后就没有援军了。”老将按着垛口上的刀痕，没有回头。\n青年把酒囊系回鞍侧，翻身上马：“身后有城，城里有人，便够了。”",
                },
            ],
        },
    },
    {
        "id": "preset_dangnianmingyue",
        "name": "当年明月 · 冷幽默通俗史话风",
        "source_kind": "preset",
        "source_ref": "当年明月（《明朝那些事儿》）",
        "tags": ["第三人称", "冷幽默", "短段反转", "人性拆解", "白话通透"],
        "card": {
            "metrics": {
                "pov": "third",
                "quote_style": "“”",
                "avg_para_chars": 52.0,
                "short_para_ratio": 0.52,
                "long_para_ratio": 0.06,
                "dialogue_ratio": 0.26,
                "avg_sent_chars": 17.5,
            },
            "narrative_voice": "大白话讲透复杂博弈，平实直白里藏着犀利冷幽默；善用现代职场/常识逻辑一眼戳破权谋伪装，调侃之余在写到气节与底线时骤然庄重滚烫。",
            "pacing_habit": "大量一两句话独立成段制造顿挫与反转包袱（先铺垫正经架势，下一行单句拆台）；复杂局势先拆成一二三点讲清利害。",
            "structural_craft": "叙事讲究“先抑后扬”与信息差悬念：先写某人看似荒唐或不起眼的举动，卖个关子，再层层剥开背后的精密算计；章末常留一句耐人寻味的断语作钩子。",
            "dialogue_archetypes": "人物对话精炼直给、潜台词极重，表面客套寒暄背后全是利益底牌的交锋，少用华丽辞藻。",
            "banned_words": ["朱元璋", "王阳明", "话说回来兄弟们", "家人们谁懂", "嘴角勾起一抹邪笑"],
            "exemplars": [
                {
                    "kind": "inner_monologue",
                    "ch": 0,
                    "text": "在场所有人都以为他疯了。毕竟拿三百残兵去堵三千精骑的退路，怎么算都是一道送命题。\n但很遗憾，他不仅没疯，甚至比大堂里任何一个人都清醒。\n因为他算准了一件事——领兵的那位大人，比他更怕死。",
                },
                {
                    "kind": "dialogue",
                    "ch": 0,
                    "text": "“大人深夜造访，只为请在下喝这杯冷茶？”\n“茶是冷的，但外头三百步兵手里的刀还是热的。”那人吹了吹浮沫，笑得很诚恳，“我来，是想替阁下省一副棺材钱。”",
                },
            ],
        },
    },
    {
        "id": "preset_luxun",
        "name": "鲁迅 · 冷峻白描与反讽洞察风",
        "source_kind": "preset",
        "source_ref": "鲁迅（小说集《呐喊》《彷徨》）",
        "tags": ["冷峻白描", "精炼短峭", "世相反讽", "细节如刀"],
        "card": {
            "metrics": {
                "pov": "third",
                "quote_style": "“”",
                "avg_para_chars": 68.0,
                "short_para_ratio": 0.36,
                "long_para_ratio": 0.12,
                "dialogue_ratio": 0.32,
                "avg_sent_chars": 19.0,
            },
            "narrative_voice": "用词极俭省老辣，白描一两笔便勾出人物骨相与窘态；叙述语调冷静克制，带不动声色的反讽与深沉悲凉，善用略带生涩却极准确的动词与转折虚词（“然而”“大约”“便”）。",
            "pacing_habit": "场面铺陈极省墨，从围观者的神色、手势与琐碎器物切入，在平淡冷寂的叙述中陡然刺出残酷真相。",
            "structural_craft": "少写宏大奇观，多借茶馆、堂屋、街头等狭小公共空间的众生反应折射核心冲突；结局忌大团圆说教，重冷寂余味与荒诞对照。",
            "dialogue_archetypes": "市井旁观者说话琐碎势利、爱打哈哈；核心人物台词短促滞重，常有欲言又止的沉默。",
            "banned_words": ["一棵是枣树", "孔乙己", "闰土", "阿Q", "不由得心中一凛", "恐怖如斯"],
            "exemplars": [
                {
                    "kind": "atmosphere",
                    "ch": 0,
                    "text": "油灯的火苗缩成豆大的一点，照出墙角几张灰暗的脸。外面的风大约是停了，然而屋里却愈发冷得紧，连堂上那口老钟的走动声，也显得格外迟钝。",
                },
                {
                    "kind": "dialogue",
                    "ch": 0,
                    "text": "掌柜的将算盘珠子拨得噼啪一响，眼皮却并不抬：“旧账尚欠着三钱，这回又拿什么抵呢？”\n那人搓着冻裂的指节，嘴唇动了动，终于没有说出话来，旁边的几个人便哄然笑开了。",
                },
            ],
        },
    },
    {
        "id": "preset_higashino",
        "name": "东野圭吾 · 冷克制社会派悬疑风",
        "source_kind": "preset",
        "source_ref": "东野圭吾（《白夜行》《嫌疑人X的献身》）",
        "tags": ["第三人称", "零煽情白描", "多视角暗线", "日常悬疑", "章末钩子"],
        "card": {
            "metrics": {
                "pov": "third",
                "quote_style": "“”",
                "avg_para_chars": 64.0,
                "short_para_ratio": 0.38,
                "long_para_ratio": 0.08,
                "dialogue_ratio": 0.44,
                "avg_sent_chars": 18.5,
            },
            "narrative_voice": "高度克制的平实白描，几乎不用华丽修辞与主观抒情，像冷静的摄影机只记录人物精确的时间、动作、视线停顿与生活证物细节，于日常平静下暗藏寒意。",
            "pacing_habit": "对话占比高且逻辑严密，通过询问、试探与细微表情破绽推进叙事，行文干净利落、毫无赘肉。",
            "structural_craft": "擅长多人物局部视角交替拼图，把关键动机藏在看似不起眼的生活细节（收据、时刻表、习惯动作）里；每章结尾必落在一个反常细节或认知错位上形成冷悬念。",
            "dialogue_archetypes": "追查者提问礼貌克制却步步紧逼；隐藏秘密者回答滴水不漏，仅在某个生活小词上出现半秒停顿。",
            "banned_words": ["桐原亮司", "唐泽雪穗", "汤川学", "倒吸一口凉气", "嘴角勾起弧度", "刹那间天地变色"],
            "exemplars": [
                {
                    "kind": "dialogue",
                    "ch": 0,
                    "text": "“周四晚上八点左右，你确实一直在店里盘点吗？”甲合上记事本，随口问道。\n乙把擦干的玻璃杯放回架子上，动作没有一丝停顿：“是的，八点十分送货员还来签过单，你可以查收据。”\n甲点了点头，目光却落在柜台角落那把伞尖还在滴水的长柄黑伞上。周四并没有下雨。",
                },
                {
                    "kind": "hook",
                    "ch": 0,
                    "text": "门锁合上的声音很轻。他站在走廊昏暗的感应灯下，低头看了一眼腕表，把那张还没拆封的车票撕成碎片，冲进了洗手池的下水道。",
                },
            ],
        },
    },
    {
        "id": "preset_gulong",
        "name": "古龙 · 极简短句留白意境风",
        "source_kind": "preset",
        "source_ref": "古龙（中后期武侠冷峻散文诗体）",
        "tags": ["第三人称", "极简短段", "留白意境", "快刀对决", "机锋台词"],
        "card": {
            "metrics": {
                "pov": "third",
                "quote_style": "“”",
                "avg_para_chars": 34.0,
                "short_para_ratio": 0.72,
                "long_para_ratio": 0.02,
                "dialogue_ratio": 0.45,
                "avg_sent_chars": 13.5,
            },
            "narrative_voice": "极简散文诗式短句，重气氛蓄势与人性孤独，不写繁复招式拆解，只写出手前的冷汗、风声与出手后的死寂。",
            "pacing_habit": "一句一段甚至半句一段，用高频换行制造呼吸停顿与拔刀前的窒息感；对决在三行之内分出胜负。",
            "structural_craft": "像悬疑推理一样写江湖冲突：先渲染神秘来客与压迫感，层层逼出秘密，高潮一击即收，绝不拖泥带水。",
            "dialogue_archetypes": "人物说话惜字如金、充满机锋与反问，常重复对方的关键词再翻出新意。",
            "banned_words": ["李寻欢", "楚留香", "陆小凤", "恐怖如斯", "滔天灵力"],
            "exemplars": [
                {
                    "kind": "atmosphere",
                    "ch": 0,
                    "text": "残秋。\n风很冷，酒却更冷。\n桌上的残烛已经烧到了尽头，握刀的手却依然稳如磐石。",
                },
                {
                    "kind": "dialogue",
                    "ch": 0,
                    "text": "“你来了？”\n“我来了。”\n“你不该来的。”那人叹了口气，慢慢转过身，“因为见过这把刀的人，从来没有一个能活着走出这道门。”",
                },
            ],
        },
    },
]


def _slug_id(prefix: str, title: str) -> str:
    clean = re.sub(r'[\\/:*?"<>|\r\n\s]+', "_", (title or "").strip()).strip(" ._")
    digest = hashlib.md5(f"{title}:{time.time_ns()}".encode("utf-8")).hexdigest()[:6]
    ascii_part = re.sub(r"[^a-zA-Z0-9_]+", "", clean)[:18].lower()
    return f"{prefix}_{ascii_part + '_' if ascii_part else ''}{digest}"


class StyleLibrary:
    """跨项目共享的全局文风资产库（默认位于书架根目录 root/_style_library/styles.db）。"""

    def __init__(self, root: Path, *, embedder=None, clock=time.time):
        self.root = Path(root)
        self.dir = self.root / "_style_library"
        self.db = DB(self.dir / "styles.db", clock=clock)
        self.db.conn.executescript(STYLE_LIBRARY_SCHEMA)
        self.embedder = embedder if embedder is not None else OpenAICompatEmbedder()
        self._seed_builtins()

    def _seed_builtins(self):
        now = self.db.clock()
        with self.db.tx():
            for item in BUILTIN_PRESETS:
                exists = self.db.one("SELECT 1 FROM style_assets WHERE id = ?", item["id"])
                if exists:
                    continue
                self.db.x(
                    "INSERT INTO style_assets(id, name, source_kind, source_ref, tags, card, chunk_count, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    item["id"],
                    item["name"],
                    item["source_kind"],
                    item["source_ref"],
                    json.dumps(item.get("tags") or [], ensure_ascii=False),
                    json.dumps(item["card"], ensure_ascii=False),
                    0,
                    now,
                    now,
                )

    def list_assets(self) -> list[dict]:
        rows = self.db.q(
            "SELECT * FROM style_assets ORDER BY CASE source_kind WHEN 'preset' THEN 1 ELSE 0 END, updated_at DESC, id"
        )
        return [self._decode_asset(r) for r in rows]

    def get_asset(self, asset_id: str) -> dict | None:
        if not asset_id:
            return None
        r = self.db.one("SELECT * FROM style_assets WHERE id = ?", asset_id)
        return self._decode_asset(r) if r else None

    def find_by_name(self, query: str) -> dict | None:
        q = (query or "").strip().lower()
        if not q:
            return None
        assets = self.list_assets()
        for a in assets:
            if a["id"].lower() == q or a["name"].lower() == q:
                return a
        for a in assets:
            if q in a["name"].lower() or q in (a["source_ref"] or "").lower():
                return a
        for a in assets:
            tokens = [t for t in re.split(r"[\s·《》()（）\-_]+", a["name"].lower()) if len(t) >= 2]
            if any(t in q for t in tokens):
                return a
        return None

    def _decode_asset(self, row) -> dict:
        card = json.loads(row["card"])
        return {
            "id": row["id"],
            "name": row["name"],
            "source_kind": row["source_kind"],
            "source_ref": row["source_ref"],
            "tags": json.loads(row["tags"] or "[]"),
            "card": card,
            "chunk_count": int(row["chunk_count"] or 0),
            "rag_enabled": int(row["chunk_count"] or 0) > 0,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def save_asset(self, *, name: str, source_kind: str, card: dict, source_ref: str = "",
                   tags: list[str] | None = None, asset_id: str | None = None,
                   chunks: list[dict] | None = None) -> dict:
        aid = asset_id or _slug_id(source_kind, name)
        now = self.db.clock()
        existing = self.db.one("SELECT created_at, chunk_count FROM style_assets WHERE id = ?", aid)
        created_at = existing["created_at"] if existing else now
        chunk_count = len(chunks) if chunks is not None else (int(existing["chunk_count"]) if existing else 0)
        clean_card = dict(card)
        clean_card["asset_id"] = aid
        clean_card["asset_name"] = name
        clean_card["source_kind"] = source_kind
        clean_card["rag_enabled"] = chunk_count > 0

        with self.db.tx():
            self.db.x(
                "INSERT INTO style_assets(id, name, source_kind, source_ref, tags, card, chunk_count, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "name = excluded.name, source_kind = excluded.source_kind, source_ref = excluded.source_ref, "
                "tags = excluded.tags, card = excluded.card, chunk_count = excluded.chunk_count, updated_at = excluded.updated_at",
                aid,
                name.strip(),
                source_kind,
                source_ref.strip(),
                json.dumps(tags or [], ensure_ascii=False),
                json.dumps(clean_card, ensure_ascii=False),
                chunk_count,
                created_at,
                now,
            )
            if chunks is not None:
                self.db.x("DELETE FROM style_chunks WHERE asset_id = ?", aid)
                for ch_item in chunks:
                    self.db.x(
                        "INSERT INTO style_chunks(asset_id, scene_kind, chapter_hint, text, embedding, meta) "
                        "VALUES (?,?,?,?,?,?)",
                        aid,
                        ch_item.get("scene_kind") or "atmosphere",
                        int(ch_item.get("chapter_hint") or 0),
                        ch_item["text"].strip(),
                        json.dumps(ch_item.get("embedding") or []),
                        json.dumps(ch_item.get("meta") or {}, ensure_ascii=False),
                    )
        return self.get_asset(aid)

    def delete_asset(self, asset_id: str) -> bool:
        row = self.db.one("SELECT source_kind FROM style_assets WHERE id = ?", asset_id)
        if not row:
            return False
        if row["source_kind"] == "preset":
            raise ValueError("内置精选名家预设卡不可删除（你可以复制或基于其微调另存新卡）")
        with self.db.tx():
            self.db.x("DELETE FROM style_chunks WHERE asset_id = ?", asset_id)
            self.db.x("DELETE FROM style_assets WHERE id = ?", asset_id)
        return True

    def list_chunks(self, asset_id: str, limit: int = 30) -> list[dict]:
        rows = self.db.q(
            "SELECT id, scene_kind, chapter_hint, text, meta FROM style_chunks WHERE asset_id = ? ORDER BY id LIMIT ?",
            asset_id, limit,
        )
        return [{
            "id": r["id"],
            "scene_kind": r["scene_kind"],
            "chapter_hint": r["chapter_hint"],
            "text": r["text"],
            "meta": json.loads(r["meta"] or "{}"),
        } for r in rows]

    async def retrieve_chunks(self, asset_id: str, query_text: str, *,
                              preferred_kinds: list[str] | None = None, top_k: int = 3) -> list[dict]:
        """按本章细纲文本做云端 Embedding 向量余弦检索 + 场景类型多样性加权，返回最契合的脱敏文风锚点。"""
        rows = self.db.q("SELECT id, scene_kind, chapter_hint, text, embedding FROM style_chunks WHERE asset_id = ?", asset_id)
        if not rows:
            return []
        q_vecs = await self.embedder.embed([query_text or "小说场景叙述与人物对话"])
        q_vec = q_vecs[0] if q_vecs else []
        pref_set = set(preferred_kinds or [])

        scored = []
        for r in rows:
            emb = json.loads(r["embedding"] or "[]")
            sim = cosine_similarity(q_vec, emb) if q_vec and emb else 0.0
            kind_bonus = 0.08 if r["scene_kind"] in pref_set else 0.0
            scored.append((sim + kind_bonus, sim, {
                "kind": r["scene_kind"],
                "ch": r["chapter_hint"],
                "text": r["text"],
                "score": round(sim, 4),
            }))
        scored.sort(key=lambda x: -x[0])

        # 兼顾最高相关性与场面多样性（避免 3 段全是纯环境或全是纯单句对话）
        chosen: list[dict] = []
        used_kinds: set[str] = set()
        for _, _, item in scored:
            if len(chosen) >= top_k:
                break
            if item["kind"] not in used_kinds or len(scored) <= top_k:
                chosen.append(item)
                used_kinds.add(item["kind"])
        for _, _, item in scored:
            if len(chosen) >= top_k:
                break
            if item not in chosen:
                chosen.append(item)
        return chosen
