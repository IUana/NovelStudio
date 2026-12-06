"""文风资产库、三通道蒸馏（名家 / 本地 EPUB+RAG / 联网）、双层驱动、续写融合、试写沙盒、Router 与 API 集成测试。"""
import asyncio
import base64
import json
from pathlib import Path
import zipfile

import httpx
import pytest

from helpers import BIBLE, Answers, Script, make_studio
from novelstudio.api import WorkspaceManager, create_app
from novelstudio.kernel.llm import FakeLLM
from novelstudio.router import Router
from novelstudio.style_distiller import (
    FakeWebFetcher,
    UnfamiliarAuthorError,
    WebDistillInsufficientError,
    distill_famous_author,
    distill_local_corpus,
    distill_web_source,
    parse_epub,
    preview_style_sandbox,
)
from novelstudio.style_library import FakeEmbedder, StyleLibrary


def _build_sample_epub(path: Path) -> Path:
    """构造一个符合 OPF/Container 标准的多章中文 .epub 电子书用于测试。"""
    container_xml = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>"""
    content_opf = """<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0">
  <manifest>
    <item id="ch1" href="text/ch1.xhtml" media-type="application/xhtml+xml"/>
    <item id="ch2" href="text/ch2.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine>
    <itemref idref="ch1"/>
    <itemref idref="ch2"/>
  </spine>
</package>"""
    ch1_xhtml = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
<head><title>第1章 残雪夜渡</title></head>
<body>
  <h1>第1章 残雪夜渡</h1>
  <p>朔风卷着碎雪扑打在黑水渡口的灯笼上，冷光摇晃不定，寒潮顺着青石板缝隙往骨头里钻。</p>
  <p>“陈玄，渡船的铁索被人斩断了！”苏青压低声音，指尖扣紧袖中的短匕，“对岸林子里至少藏了十名刀客。”</p>
  <p>陈玄心想这绝不是巧合，昨夜密信刚出玄武城，今夜黑水渡便断了退路，沉默良久后意识到内鬼就在身边。</p>
</body>
</html>"""
    ch2_xhtml = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
<head><title>第2章 破庙拔刀</title></head>
<body>
  <h1>第2章 破庙拔刀</h1>
  <p>刀光骤然劈开风雪！陈玄侧身闪过迎面猛刺的长枪，左掌拍碎木栏，反手拔刀横斩，逼退冲在最前的黑衣头目。</p>
  <p>“把九幽残卷交出来，留你全尸！”头目捂住渗血的虎口冷笑。</p>
  <p>陈玄擦去刀锋血迹，刚要追问幕后主使，却没料到身后破庙神像底座忽然传来一阵沉闷的机括转动声……</p>
</body>
</html>"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("META-INF/container.xml", container_xml)
        zf.writestr("OEBPS/content.opf", content_opf)
        zf.writestr("OEBPS/text/ch1.xhtml", ch1_xhtml)
        zf.writestr("OEBPS/text/ch2.xhtml", ch2_xhtml)
    return path


def test_style_library_builtins_and_famous_author_familiarity_gate(tmp_path):
    lib = StyleLibrary(tmp_path, embedder=FakeEmbedder())
    assets = lib.list_assets()
    preset_ids = {a["id"] for a in assets}
    assert {"preset_jiangnan_longzu", "preset_dangnianmingyue", "preset_luxun", "preset_higashino"} <= preset_ids

    # 内置名家预设受保护不可删除
    with pytest.raises(ValueError, match="不可删除"):
        lib.delete_asset("preset_luxun")
    assert lib.find_by_name("东野圭吾")["id"] == "preset_higashino"
    assert lib.find_by_name("当年明月")["id"] == "preset_dangnianmingyue"

    # 通道 A：不熟悉的冷门作者触发熟知度拦截，引导转走本地或联网通道
    unfamiliar_llm = FakeLLM(completions=Answers(author_check=[{
        "known": False,
        "confidence": "low",
        "representative_works": [],
        "style_summary": "该作者为近期虚构新晋ID，不在预训练可靠语料中",
    }]))
    with pytest.raises(UnfamiliarAuthorError, match="本地语料 RAG 蒸馏"):
        asyncio.run(distill_famous_author(lib, unfamiliar_llm, author="虚构2026新作者九九"))

    # 通道 A：熟知名家成功蒸馏双层文风卡并屏蔽玩梗词
    famous_llm = FakeLLM(completions=Answers(
        author_check=[{
            "known": True,
            "confidence": "high",
            "representative_works": ["庆余年", "间客"],
            "style_summary": "细腻温润的日常铺垫与骤然爆发的理想主义锋芒交织",
        }],
        author_distill=[{
            "tags": ["第三人称", "细腻绵密", "朝堂机锋"],
            "metrics": {"pov": "third", "quote_style": "“”", "avg_para_chars": 82.0,
                        "short_para_ratio": 0.28, "dialogue_ratio": 0.36, "avg_sent_chars": 22.0},
            "narrative_voice": "行文绵密考究，擅长于春雨檐角等温润琐事中暗藏杀机。",
            "pacing_habit": "慢铺垫快收刀，对话机锋绵里藏针。",
            "structural_craft": "多线布局草蛇灰线，高潮前必有极静谧的日常对照。",
            "dialogue_archetypes": "主角表面懒散谦和、内里锋利；权臣说话滴水不漏。",
            "banned_words": ["范闲", "庆帝", "恐怖如斯"],
            "exemplars": [
                {"kind": "dialogue", "text": "“这碗茶凉了半刻。”青年拢了拢袖口，笑意温和，“大人想等的人，怕是进不了这道城门了。”"},
                {"kind": "atmosphere", "text": "细雨把石阶洗得发青，廊下的竹帘半卷着，听不见外街半点马蹄声。"},
            ],
        }],
    ))
    saved = asyncio.run(distill_famous_author(lib, famous_llm, author="猫腻", work="庆余年"))
    assert saved["source_kind"] == "author"
    assert "猫腻" in saved["name"]
    assert "范闲" in saved["card"]["banned_words"]
    assert saved["card"]["structural_craft"].startswith("多线布局")


def test_epub_local_rag_distill_and_full_pipeline_dual_layer_injection(tmp_path):
    epub_file = _build_sample_epub(tmp_path / "blackwater.epub")
    parsed_chs = parse_epub(epub_file)
    assert len(parsed_chs) == 2
    assert parsed_chs[0]["title"] == "第1章 残雪夜渡"

    embedder = FakeEmbedder()
    lib = StyleLibrary(tmp_path / "root", embedder=embedder)

    def fake_deidentify(messages):
        user_txt = messages[-1]["content"]
        arr = json.loads(user_txt.split("\n", 1)[1])
        items = []
        for it in arr:
            cleaned = (it["text"]
                       .replace("陈玄", "青年")
                       .replace("苏青", "少女")
                       .replace("黑水渡", "古渡")
                       .replace("玄武城", "主城")
                       .replace("九幽残卷", "秘卷"))
            items.append({"idx": it["idx"], "text": cleaned})
        return {"items": items, "source_terms": ["陈玄", "苏青", "九幽残卷"]}

    distill_ans = Answers(
        style_deidentify=[fake_deidentify],
        corpus_distill=[{
            "tags": ["风雪武侠", "快刀悬疑"],
            "narrative_voice": "风雪肃杀感浓烈，动作干脆凌厉，对话紧绷。",
            "pacing_habit": "短促动作与暗流心理交替。",
            "structural_craft": "风雪危局开篇，章末必留机关或内鬼反转钩子。",
            "dialogue_archetypes": "主角冷静果决，同伴急促警觉。",
            "banned_words": ["邪魅一笑"],
        }],
        style_sandbox=[{
            "paragraphs": [
                "寒风吹灭了驿站门廊的残灯，青年按住刀柄立在阴影里。",
                "“外头马蹄声不对。”同伴低声提醒，“至少来了八骑。”",
            ],
            "craft_note": "复刻了风雪肃杀环境与短促警戒台词。",
        }],
    )
    llm_distill = FakeLLM(completions=distill_ans)
    rag_asset = asyncio.run(distill_local_corpus(
        lib, llm_distill, source_path=epub_file, title="黑水渡 · 肃杀快刀风", max_chunks=20,
    ))
    assert rag_asset["rag_enabled"] is True and rag_asset["chunk_count"] >= 2
    # 原著专有名词已被自动收进禁用词防串味，且存储的脱敏切片中不再含“陈玄”
    assert "陈玄" in rag_asset["card"]["banned_words"]
    stored_chunks = lib.list_chunks(rag_asset["id"])
    assert all("陈玄" not in c["text"] for c in stored_chunks)

    # 验证 200 字试写沙盒动态向量召回
    sb = asyncio.run(preview_style_sandbox(
        lib, llm_distill, scene_prompt="风雪驿站拔刀激战突围", asset_id=rag_asset["id"],
    ))
    assert len(sb["paragraphs"]) == 2
    assert sb["used_exemplars"] and all("陈玄" not in e["text"] for e in sb["used_exemplars"])

    # 将该 RAG 文风卡挂载到一本全新修仙小说，跑通 IDEA -> BIBLE -> OUTLINE -> CH_PLAN -> DRAFT
    ch1_plan = {
        "story_day": 1,
        "scenes": [{"id": "s1", "location": "l_qingyun", "characters": ["c_linhan", "c_suyao"]}],
        "beats": [{"id": "b1", "scene": "s1", "text": "林寒与苏瑶在演武场拔剑激战突围", "threads": []}],
    }
    captured_contexts: list[str] = []

    def writer_capture(task, _messages):
        captured_contexts.append(task["context"])
        return {"paragraphs": [
            {"scene": "s1", "text": "寒风掠过青云宗演武场，林寒握紧长剑横身挡在石阶前。"},
            {"scene": "s1", "text": "“小心左侧暗器！”苏瑶低声示警，剑锋已劈开迎面寒光。"},
        ]}

    bible_1ch = json.loads(json.dumps(BIBLE))
    bible_1ch["threads"] = [{"id": "t_jade", "title": "残玉的来历", "plant_ch": 1, "payoff_ch": 1}]

    script = Script(
        architect_bible=[bible_1ch],
        architect_outline=[{"chapters": [{"ch": 1, "title": "雪夜拔剑", "summary": "演武场突围", "act": "第一幕"}]}],
        architect_ch_plan=[ch1_plan],
        writer_draft=[writer_capture],
    )
    answers = Answers(
        style_voices=[{
            "character_voices": [
                {"entity": "c_linhan", "voice": "冷峻少言，危机时刻句式极短"},
                {"entity": "c_suyao", "voice": "敏锐克制，示警干脆利落"},
            ]
        }],
    )
    studio = make_studio(
        tmp_path / "root" / "new_book",
        script,
        answers,
        n_chapters=1,
        target_chars=55,
        auto_approve=True,
        style_root=tmp_path / "root",
        embedder=embedder,
    )
    studio.start("少年林寒在演武场查明残玉真相", style_asset_id=rag_asset["id"])
    final_state = asyncio.run(studio.run_until_blocked())
    assert final_state == "DONE"

    # 1) BIBLE 获批后自动派生了本书专属角色口吻卡
    book_style = studio.plan("style")
    assert {v["entity"] for v in book_style["character_voices"]} == {"c_linhan", "c_suyao"}
    # 2) 章法结构层（style_craft）已同时注入 Architect 的 OUTLINE 与 CH_PLAN 任务
    assert "style_craft" in script.tasks["architect_outline"][0]
    assert "反转钩子" in script.tasks["architect_outline"][0]["style_craft"]["structural_craft"]
    assert "style_craft" in script.tasks["architect_ch_plan"][0]
    # 3) Writer 的 Context Pack 注入了云端 Embedding 动态召回的脱敏锚点与派生口吻卡
    assert captured_contexts
    ctx_blob = captured_contexts[0]
    assert "动态检索文风锚点" in ctx_blob
    assert "· 林寒：冷峻少言" in ctx_blob
    exemplar_section = ctx_blob.split("动态检索文风锚点", 1)[1]
    assert "陈玄" not in exemplar_section and "九幽残卷" not in exemplar_section


def test_web_distill_paywall_guard_and_public_fetch(tmp_path):
    lib = StyleLibrary(tmp_path, embedder=FakeEmbedder())

    # VIP 付费墙或人机验证严格止步并抛出引导异常，绝不强爬
    blocked_fetcher = FakeWebFetcher(
        search_results=[],
        pages={"https://vip.example.com/ch1": {"url": "https://vip.example.com/ch1", "blocked": True,
                                               "reason": "检测到 VIP 付费墙、登录限制或人机验证", "paragraphs": []}},
    )
    with pytest.raises(WebDistillInsufficientError, match="VIP 付费墙") as exc_info:
        asyncio.run(distill_web_source(lib, FakeLLM(), urls=["https://vip.example.com/ch1"], web_fetcher=blocked_fetcher))
    assert exc_info.value.blocked_urls

    # 公开试读页面 + 搜索书评聚合蒸馏入库
    ok_fetcher = FakeWebFetcher(
        search_results=[{"title": "《迷雾航线》书评", "url": "https://rev.example.com/1",
                         "snippet": "作者擅长用航海日志般的精确数字与冷幽默短句推进悬念，结尾常有认知错位反转。"}],
        pages={"https://pub.example.com/ch1": {
            "url": "https://pub.example.com/ch1",
            "blocked": False,
            "title": "第1章 偏航十七海里",
            "paragraphs": [
                "罗盘指针在凌晨三点十七分彻底停摆，海雾像一堵浸了油的灰墙压上甲板。",
                "“大副，海图上没有这座灯塔。”瞭望手声音发紧。",
                "船长合上铜壳怀表，只说了一句：“把所有舱门从里面反锁。”",
                "柴油机在脚底发出沉闷的喘息，没人注意到船尾救生艇已经少了一艘。",
            ],
        }},
    )
    web_llm = FakeLLM(completions=Answers(web_distill=[{
        "tags": ["航海悬疑", "精确白描"],
        "metrics": {"pov": "third", "quote_style": "“”", "avg_para_chars": 48.0,
                    "short_para_ratio": 0.55, "dialogue_ratio": 0.4, "avg_sent_chars": 16.0},
        "narrative_voice": "航海仪器般精确克制的冷白描。",
        "pacing_habit": "短段快切，对话直指异常。",
        "structural_craft": "以精确时刻与反常物证切入，章末留静默悬念。",
        "dialogue_archetypes": "船员紧绷简短，指挥者沉稳冷硬。",
        "banned_words": ["恐怖如斯"],
        "exemplars": [{"kind": "hook", "text": "探照灯扫过空荡荡的甲板，铁链还在轻轻晃动。"}],
    }]))
    asset = asyncio.run(distill_web_source(
        lib, web_llm, query="迷雾航线", urls=["https://pub.example.com/ch1"], web_fetcher=ok_fetcher,
    ))
    assert asset["source_kind"] == "web"
    assert "迷雾航线" in asset["name"]


def test_continuation_blend_export_router_adjust_style_and_fastapi_endpoints(tmp_path):
    root = tmp_path / "bookshelf"
    draft_file = tmp_path / "first_person_draft.md"
    draft_file.write_text(
        "# 《北境孤刀》\n\n"
        "## 第1章 关外残雪\n\n"
        "我蹲在破庙角落擦着断刀，风雪从门缝灌进来。\n\n"
        "「别回京城。」陆沉把铁匣塞进我怀里，「暗桩已经全折了。」\n",
        encoding="utf-8",
    )
    my_bible = {
        "title": "北境孤刀",
        "premise": "边军刀客调查铁匣暗桩案。",
        "realms": [],
        "entities": [
            {"id": "c_me", "kind": "character", "name": "裴烬", "aliases": ["老裴"], "tier": "main"},
            {"id": "c_luchen", "kind": "character", "name": "陆沉", "tier": "main"},
            {"id": "l_temple", "kind": "location", "name": "破庙", "tier": "main"},
        ],
        "initial": [{"entity": "c_me", "slot": "位置", "value": "破庙"}],
        "threads": [{"id": "t_box", "title": "铁匣秘密", "plant_ch": 1, "payoff_ch": 2}],
        "rules": [],
    }
    script = Script(
        architect_bible=[my_bible],
        architect_outline=[{"chapters": [{"ch": 2, "title": "雪驿迷踪", "summary": "驿站追查", "act": "续篇"}]}],
    )
    answers = Answers(
        extract=[{"deltas": [], "story_day": 1, "summary": "裴烬在破庙接过陆沉的铁匣。"}],
        style_distill=[{
            "narrative_voice": "粗粝边塞第一人称叙事",
            "pacing_habit": "短句冷硬",
            "structural_craft": "开场直入风雪危局",
            "dialogue_archetypes": "边军汉子惜字如金",
            "character_voices": [{"entity": "陆沉", "voice": "急促低沉，交代遗言般短促"}],
            "banned_words": ["恐怖如斯"],
        }],
        router=[{
            "intent": "adjust_style",
            "slots": {"asset_name": "当年明月", "blend": True, "instruction": ""},
            "question": "",
        }],
    )
    embedder = FakeEmbedder()
    studio = make_studio(
        root / "lone_blade", script, answers, n_chapters=2, style_root=root, embedder=embedder,
    )

    # 1) 续写导入同时启用「保设定换文笔」融合东野圭吾卡：保留第一人称「我」+「」引号 + 陆沉口吻，叠加东野圭吾修辞与章法
    asyncio.run(studio.import_project(
        manuscript=draft_file, total_chapters=2, style_asset_id="preset_higashino", blend_style=True,
    ))
    blended = studio.plan("style")
    assert blended["source_kind"] == "hybrid"
    assert blended["metrics"]["pov"] == "first"
    assert blended["metrics"]["quote_style"] == "「」"
    assert blended["character_voices"] == [{"entity": "c_luchen", "voice": "急促低沉，交代遗言般短促"}]
    assert "摄影机" in blended["narrative_voice"]
    assert "style_craft" in script.tasks["architect_outline"][0]

    # 2) 将本书文风（含原稿人物名引句）一键脱敏沉淀到全局文风资产库
    studio._save_plan("style", 0, {
        **blended,
        "exemplars": [{"kind": "dialogue", "ch": 1, "text": "「别回京城。」陆沉在破庙对裴烬低声说。"}],
    }, approved=1)
    exported = asyncio.run(studio.export_style_asset(name="我的边塞第一人称风"))
    assert exported["source_kind"] == "manuscript"
    assert all("陆沉" not in e["text"] and "裴烬" not in e["text"] and "破庙" not in e["text"]
               for e in exported["card"]["exemplars"])

    # 3) Router 的 adjust_style 意图：先返回预览任务不直接改库，confirm + run_tasks 后才真正生效（D3/D7 不变量）
    r = Router(studio)
    prop = asyncio.run(r.handle("后续章节切换融合当年明月的风格"))
    assert prop["type"] == "proposal" and "当年明月" in prop["preview"]
    assert studio.plan("style")["asset_id"] == "preset_higashino"  # 确认前未改库！
    r.confirm(prop["task_id"])
    asyncio.run(studio.run_tasks())
    assert studio.plan("style")["asset_id"] == "preset_dangnianmingyue"
    assert studio.plan("style")["metrics"]["pov"] == "first"  # blend=True 仍保留第一人称！

    # 4) 验证 FastAPI 文风工坊接口（/api/styles、Base64 EPUB 上传蒸馏、挂载与导出）
    epub_bytes = _build_sample_epub(tmp_path / "upload_test.epub").read_bytes()
    api_llm = FakeLLM(completions=Answers(
        style_deidentify=[{"items": [{"idx": 0, "text": "脱敏片段一"}, {"idx": 1, "text": "脱敏片段二"}],
                           "source_terms": ["陈玄"]}],
        corpus_distill=[{"tags": ["测试RAG"], "narrative_voice": "API上传蒸馏腔调",
                         "pacing_habit": "明快", "structural_craft": "紧凑",
                         "dialogue_archetypes": "简练", "banned_words": []}],
        style_sandbox=[{"paragraphs": ["试写第一段。", "“试写第二段台词。”"], "craft_note": "对齐目标节奏"}],
    ))
    studio.llm.llm = api_llm
    mgr = WorkspaceManager(studio, root=root, llm_factory=lambda: api_llm, embedder=embedder)
    app = create_app(mgr)

    async def _exercise_api():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            res_list = await client.get("/api/styles")
            assert res_list.status_code == 200
            assert len(res_list.json()["assets"]) >= 7  # 6 内置 + 1 刚刚导出的个人卡

            res_local = await client.post("/api/styles/distill/local", json={
                "title": "API上传EPUB测试卡",
                "files": [{"name": "upload_test.epub", "content": base64.b64encode(epub_bytes).decode("ascii"),
                           "encoding": "base64"}],
                "max_chunks": 20,
            })
            assert res_local.status_code == 200
            new_aid = res_local.json()["asset"]["id"]
            assert res_local.json()["asset"]["rag_enabled"] is True

            res_sb = await client.post("/api/styles/sandbox", json={"asset_id": new_aid, "scene_prompt": "雪夜试探"})
            assert res_sb.status_code == 200 and len(res_sb.json()["paragraphs"]) == 2

            res_mount = await client.post("/api/styles/mount", json={"asset_id": new_aid, "blend": True})
            assert res_mount.status_code == 200
            assert res_mount.json()["style"]["asset_id"] == new_aid

    asyncio.run(_exercise_api())
