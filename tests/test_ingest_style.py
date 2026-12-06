"""残稿续写、提纲重构思、冷热分层抽取、三级压缩记忆与文风口吻蒸馏/审校测试。"""
import asyncio
import json

import pytest

from helpers import PLAN, Answers, Script, make_studio, seeded, write_chapter
from novelstudio.architect import apply_bible, validate_bible
from novelstudio.context import build_pack, ensure_arc_summaries, recall_notes
from novelstudio.detect import detect
from novelstudio.ingest import parse_manuscript
from novelstudio.review import interactive_review, write_review
from novelstudio.style import analyze_metrics

MYSTERY_BIBLE = {
    "title": "雾港残钟",
    "premise": "刑警沈渡追查旧港钟楼连环失踪案。",
    "realms": [],
    "entities": [
        {"id": "c_shendu", "kind": "character", "name": "沈渡", "aliases": ["沈队"], "tier": "main"},
        {"id": "c_guqing", "kind": "character", "name": "顾青", "tier": "main"},
        {"id": "l_dock", "kind": "location", "name": "旧港码头", "tier": "main"},
        {"id": "l_tower", "kind": "location", "name": "钟楼", "tier": "main"},
        {"id": "i_watch", "kind": "item", "name": "停摆怀表", "tier": "main"},
    ],
    "initial": [
        {"entity": "c_shendu", "slot": "位置", "value": "旧港码头"},
        {"entity": "c_shendu", "slot": "目标", "value": "查清钟楼失踪真相"},
        {"entity": "c_guqing", "slot": "位置", "value": "钟楼"},
    ],
    "threads": [{"id": "t_watch", "title": "怀表内盖刻字的秘密", "plant_ch": 1, "payoff_ch": 3}],
    "rules": [{"kind": "world", "key": "宵禁", "value": "雾港每晚子时封锁航道"}],
}


def test_parse_manuscript_single_file_dir_and_unchaptered_fallback(tmp_path):
    # 1) 带书名与中英混合章头的单文件（含 GB18030 编码兼容）
    single = tmp_path / "draft_gbk.txt"
    content = (
        "《雾港残钟》\n\n"
        "第一章 旧港夜雨\n"
        "\u3000\u3000海雾漫过生锈的缆桩，沈渡按住腰间配枪。\n"
        "\u3000\u3000“死者手里攥着一只停摆怀表。”顾青低声说。\n\n"
        "第2章 钟楼残影\n"
        "钟楼顶层的齿轮卡着半截染血袖扣。\n"
    )
    single.write_bytes(content.encode("gb18030"))
    chs = parse_manuscript(single)
    assert [(c["ch"], c["title"], len(c["paragraphs"])) for c in chs] == [
        (1, "旧港夜雨", 2),
        (2, "钟楼残影", 1),
    ]
    assert not chs[0]["paragraphs"][0].startswith("\u3000")

    # 2) 分章目录：自然排序保证「第2章」排在「第10章」前面，且自动忽略 review.md
    folder = tmp_path / "split_dir"
    folder.mkdir()
    (folder / "第10章_收网.md").write_text("# 第十章 收网\n\n十章正文。", encoding="utf-8")
    (folder / "第2章_线索.md").write_text("# 第二章 线索\n\n二章正文。", encoding="utf-8")
    (folder / "review.md").write_text("审阅单不应被当成章节", encoding="utf-8")
    dir_chs = parse_manuscript(folder)
    assert [c["title"] for c in dir_chs] == ["线索", "收网"]

    # 3) 无章头长文按段落边界自动切块
    raw_file = tmp_path / "no_head.txt"
    raw_file.write_text("\n\n".join([f"这是第{i}段测试叙述文字，长度适中。" * 3 for i in range(6)]), encoding="utf-8")
    chunked = parse_manuscript(raw_file, chunk_chars=120)
    assert len(chunked) >= 2 and all(c["paragraphs"] for c in chunked)


def test_genre_generalization_empty_realms_and_idempotent_bible(tmp_path):
    s = make_studio(tmp_path, n_chapters=5)
    bible = json.loads(json.dumps(MYSTERY_BIBLE))
    validate_bible(bible, {"n_chapters": 5})
    assert bible["initial"][0]["value"] == "l_dock"  # 中文地点名自动归一为实体 id
    apply_bible(s, bible)
    assert s.canon.realms() == []

    # 写入第 1 章抽取增量后再次 apply_bible（模拟 AWAIT_ONBOARD 修订设定集），不破坏第 1 章事实
    write_chapter(
        s, 1, [("s1", "沈渡在钟楼底层捡起停摆怀表。")],
        plan={"story_day": 1, "scenes": [{"id": "s1", "location": "l_tower", "characters": ["c_shendu"]}],
              "beats": [{"id": "b1", "scene": "s1", "text": "捡起怀表"}]},
        raw={"deltas": [{"entity": "c_shendu", "slot": "持有物", "key": "i_watch", "op": "set",
                         "value": "随身证物袋", "quote": "沈渡在钟楼底层捡起停摆怀表"}]},
    )
    bible2 = json.loads(json.dumps(bible))
    bible2["entities"][0]["aliases"] = ["老沈"]
    apply_bible(s, bible2)
    assert s.canon.resolve("老沈") == "c_shendu" and s.canon.resolve("沈队") == "c_shendu"
    assert s.canon.state_after(1, "c_shendu", "持有物")[0]["value"] == "随身证物袋"


def test_style_metrics_pov_exemplars_and_blocking_lint_and_voice_drift(tmp_path):
    # 第一人称 vs 含第一人称台词和成语的第三人称
    m_first = analyze_metrics([
        "我推开钟楼生锈的铁门，潮湿的霉味扑面而来。",
        "「别动。」顾青在暗处盯着我，「你来晚了。」",
    ])
    assert m_first["pov"] == "first" and m_first["quote_style"] == "「」"

    m_third = analyze_metrics([
        "沈渡陷入忘我之境，目光死死锁住钟摆。",
        "“我绝不会放过凶手，你我都很清楚。”沈渡低声对顾青说。",
    ])
    assert m_third["pov"] == "third" and m_third["quote_style"] == "“”"

    # 挂载第三人称文风档案 + 禁用词 + 角色口吻卡，验证 detect() 的拦截与误报过滤
    ans = Answers(editorial=[{
        "motivation": [],
        "beats": [{"beat": "b1", "covered": True, "quote": "沈渡推门走进演武场"}],
        "voice_drift": [
            {"entity": "林寒", "quote": "人家好怕怕呀师姐", "why": "原稿林寒惜字如金，不会撒娇叠词", "severity": "high"},
            {"entity": "林寒", "quote": "完全不存在的台词引句", "why": "幻觉引句应被丢弃", "severity": "high"},
        ],
    }])
    s = seeded(tmp_path, answers=ans)
    s._save_plan("style", 0, {
        "metrics": {"pov": "third", "avg_para_chars": 65.0, "short_para_ratio": 0.3,
                    "dialogue_ratio": 0.4, "avg_sent_chars": 20.0, "quote_style": "“”"},
        "narrative_voice": "冷硬克制",
        "pacing_habit": "短促有力",
        "character_voices": [{"entity": "c_linhan", "voice": "沉默冷峻，从不用叠词或感叹撒娇"}],
        "banned_words": ["邪魅一笑"],
        "exemplars": [{"kind": "dialogue", "ch": 1, "text": "“走。”林寒只吐出一个字。"}],
    }, approved=1)

    # 先验证正常第三人称（引号内有“我”+ 成语“忘我”）不会误报 POV 漂移
    v_clean = write_chapter(s, 1, [
        ("s1", "林寒陷入忘我之境，缓步推门走进演武场。"),
        ("s1", "“我明白你的意思。”林寒看着苏瑶平静开口。"),
    ], plan=PLAN, final=False)
    clean_cands = asyncio.run(detect(s, 1, v_clean, editorial_checks=False))
    assert clean_cands == []

    # 再验证引号外出现第一人称“我” + 命中禁用词 + 角色口吻严重 OOC 均被拦截为 blocking 候选
    v_bad = write_chapter(s, 1, [
        ("s1", "沈渡推门走进演武场，我心里忽然涌起一阵不安。"),
        ("s1", "林寒邪魅一笑，对着苏瑶说道：“人家好怕怕呀师姐。”"),
    ], plan=PLAN, final=False)
    cands = asyncio.run(detect(s, 1, v_bad))
    sources = {c.source: c for c in cands}
    assert "lint:pov" in sources and sources["lint:pov"].blocking
    assert "lint:banned:邪魅一笑" in sources and sources["lint:banned:邪魅一笑"].blocking
    assert "editorial:voice" in sources and sources["editorial:voice"].blocking
    assert "林寒" in sources["editorial:voice"].message
    # 编造引句的那条 voice_drift 已被 verify() 拒收
    assert len([c for c in cands if c.source == "editorial:voice"]) == 1


def test_short_manuscript_continuation_checkpoint_resume_and_onboard_review_to_done(tmp_path):
    draft_path = tmp_path / "half_book.md"
    draft_path.write_text(
        "# 《雾港残钟》\n\n"
        "## 第1章 旧港夜雨\n\n"
        "夜雨砸在旧港码头的铁皮棚上，沈渡蹲下身检查那只停摆怀表。\n\n"
        "“表盖内侧刻着七号仓。”顾青撑着黑伞站在他身后。\n\n"
        "## 第2章 钟楼暗格\n\n"
        "两人连夜赶到钟楼，沈渡在铜钟夹层里摸出半页货运账册，左肩却被暗箭擦伤。\n",
        encoding="utf-8",
    )
    old_outline = tmp_path / "old_outline.md"
    old_outline.write_text("原定提纲：第2章沈渡毫发无伤；第3章去钟楼地下室抓捕内鬼。", encoding="utf-8")

    ch1_ext = {
        "deltas": [{"entity": "c_shendu", "slot": "持有物", "key": "i_watch", "op": "set",
                    "value": "表盖刻有七号仓", "quote": "沈渡蹲下身检查那只停摆怀表"}],
        "notes": [{"entity": "i_watch", "text": "怀表指针停在十一点四十七分，内盖刻着七号仓",
                   "quote": "表盖内侧刻着七号仓"}],
        "threads": [{"thread": "t_watch", "kind": "plant", "quote": "沈渡蹲下身检查那只停摆怀表"}],
        "story_day": 1,
        "summary": "沈渡在旧港码头发现刻有七号仓的停摆怀表。",
    }
    ch2_ext = {
        "deltas": [
            {"entity": "c_shendu", "slot": "位置", "op": "set", "value": "l_tower", "quote": "两人连夜赶到钟楼"},
            {"entity": "c_shendu", "slot": "伤势", "key": "左肩", "op": "set", "value": "暗箭擦伤", "days": 7,
             "quote": "左肩却被暗箭擦伤"},
        ],
        "story_day": 2,
        "summary": "沈渡与顾青在钟楼找到半页账册，沈渡左肩被暗箭擦伤。",
    }

    def boom_extract(_messages):
        raise RuntimeError("第2章抽取中途断网")

    ch3_plan = {
        "story_day": 3,
        "scenes": [{"id": "s1", "location": "l_dock", "characters": ["c_shendu", "c_guqing"]}],
        "beats": [{"id": "b1", "scene": "s1", "text": "沈渡按停摆怀表的七号仓刻字在码头货仓收网",
                   "threads": [{"thread": "t_watch", "kind": "resolve"}]}],
    }

    script = Script(
        architect_bible=[json.loads(json.dumps(MYSTERY_BIBLE))],
        architect_outline=[
            {"chapters": [{"ch": 3, "title": "地下暗室", "summary": "在钟楼地下室追查内鬼", "act": "终幕"}]},
            {"chapters": [{"ch": 3, "title": "七号货仓", "summary": "在旧港码头七号货仓围捕真凶", "act": "终幕"}]},
        ],
        architect_ch_plan=[ch3_plan],
        writer_draft=[{"paragraphs": [
            {"scene": "s1", "text": "海雾未散，沈渡按住左肩渗血的绷带，推开旧港码头七号货仓的铁门。"},
            {"scene": "s1", "text": "“停摆怀表指的就是这儿。”沈渡亮出证物袋，阴影里的内鬼终于垂下双手。"},
        ]}],
    )
    answers = Answers(
        extract=[
            ch1_ext,
            boom_extract,  # 第一次导入在第 2 章失败
            ch2_ext,       # 断点重跑直接从第 2 章接着抽
            {"deltas": [{"entity": "c_shendu", "slot": "位置", "op": "set", "value": "l_dock",
                         "quote": "推开旧港码头七号货仓的铁门"}],
             "threads": [{"thread": "t_watch", "kind": "resolve", "quote": "停摆怀表指的就是这儿"}],
             "story_day": 3, "summary": "沈渡在七号货仓揭开怀表秘密并抓获内鬼。"},
        ],
        style_distill=[{
            "narrative_voice": "冷硬派刑侦叙事，雨雾感官细节密集",
            "pacing_habit": "动作与短对话交替推进",
            "character_voices": [{"entity": "沈渡", "voice": "言简意赅，审讯时压迫感强"}],
            "banned_words": ["不禁微微一笑", "恐怖如斯"],
        }],
        onboard_route=[{"targets": ["style", "outline"]}],
        style_revise=[{
            "override_pov": "third",
            "narrative_voice": "极简冷硬派叙事，少形容词多动词",
            "pacing_habit": "短句快切",
            "character_voices": [{"entity": "c_shendu", "voice": "极度惜字如金，每句不超过十个字"}],
            "banned_words": ["恐怖如斯"],
        }],
    )

    home = tmp_path / "project"
    s = make_studio(home, script, answers, target_chars=55)

    # 第一次导入：在第 2 章抽取处中断，验证游标已保存第 1 章进度与设定集
    with pytest.raises(RuntimeError, match="中途断网"):
        asyncio.run(s.import_project(manuscript=draft_path, outline_doc=old_outline,
                                     prompt="保持冷硬悬疑质感", total_chapters=3))
    assert s.db.get("ingest:bible_done") is True
    assert s.db.get("ingest:extracted_upto") == 1

    # 第二次重跑同一导入命令：自动跳过已完成的设定集与第 1 章抽取，无缝续跑到 AWAIT_ONBOARD
    info = asyncio.run(s.import_project(manuscript=draft_path, outline_doc=old_outline,
                                        prompt="保持冷硬悬疑质感", total_chapters=3))
    assert info["written_ch"] == 2 and info["start_ch"] == 3
    assert len(script.tasks["architect_bible"]) == 1  # 断点续传没有重复跑 Bible
    assert "conflict_rule" in script.tasks["architect_bible"][0]
    assert "左肩" in "\n".join(script.tasks["architect_outline"][0]["state_at_cutoff"]["state"])
    assert s.machine()["state"] == "AWAIT_ONBOARD"

    md = write_review(s).read_text(encoding="utf-8")
    assert "雾港残钟" in md and "左肩" in md and "角色口吻卡" in md and "第 3 章" in md

    # 进入交互审阅向导：先输入自然语言同时调整口吻与第 3 章粗纲，再按 1 确认接管
    inputs = iter(["沈渡说话再极简惜字如金一点，第3章改在旧港码头七号货仓收网", "1"])
    logs = []
    assert asyncio.run(interactive_review(s, input_fn=lambda _: next(inputs), output_fn=logs.append)) == "approved"
    outline_chs = s.plan("outline")["chapters"]
    assert [c["ch"] for c in outline_chs] == [1, 2, 3]
    assert outline_chs[0]["act"] == "已写原稿" and "七号货仓" in outline_chs[2]["summary"]
    assert "极度惜字如金" in s.plan("style")["character_voices"][0]["voice"]

    # 启动状态机自动续写第 3 章直至完结，验证 Writer Context Pack 同时拿到了状态、文风锚点与第 1 章怀表细节备注
    assert asyncio.run(s.run_until_blocked()) == "DONE"
    writer_ctx = script.tasks["writer_draft"][0]["context"]
    assert "伤势[左肩] = 暗箭擦伤" in writer_ctx
    assert "写作风格与口吻锚点" in writer_ctx and "极度惜字如金" in writer_ctx
    assert "关联前文细节与备注" in writer_ctx and "十一点四十七分" in writer_ctx
    assert s.chapters.finals() == [1, 2, 3]
    exported = s.export()
    assert exported["chapters"] == 3


def test_long_manuscript_cold_hot_adaptive_ingest_arc_pyramid_and_note_recall(tmp_path):
    # 构造 32 章长残稿（> 30 章）：前 17 章走 5 章合批（4 批），后 15 章（18..32）走逐章精抽，自动浓缩 3 卷十章摘要
    ms_dir = tmp_path / "long_ms"
    ms_dir.mkdir()
    for i in range(1, 33):
        extra = "沈渡把那只刻着七号暗码的停摆怀表收进内袋。" if i == 20 else "风雪笼罩着旧港长街。"
        (ms_dir / f"{i:03d}.txt").write_text(
            f"第{i}章 风雪第{i}夜\n\n沈渡走过旧港码头第{i}号栈桥。{extra}\n\n“继续查。”沈渡对顾青说。\n",
            encoding="utf-8",
        )

    bible = json.loads(json.dumps(MYSTERY_BIBLE))
    bible["threads"][0]["payoff_ch"] = 40

    def fake_batch(messages):
        text = messages[1]["content"]
        chs = [int(x) for x in __import__("re").findall(r"### 第 (\d+) 章", text)]
        return {"chapters": [{"ch": c, "story_day": c, "summary": f"第{c}章冷区合批摘要", "deltas": [], "threads": []}
                             for c in chs]}

    def fake_hot_extract(messages):
        text = messages[1]["content"]
        ch = int(__import__("re").match(r"第 (\d+) 章", text).group(1))
        notes = ([{"entity": "i_watch", "text": "怀表暗藏七号暗码机关", "quote": "刻着七号暗码的停摆怀表"}]
                 if ch == 20 else [{"entity": "l_dock", "text": f"第{ch}章普通街景记录", "quote": f"旧港码头第{ch}号栈桥"}])
        return {"deltas": [], "notes": notes, "threads": [], "story_day": ch, "summary": f"第{ch}章热区精抽摘要"}

    script = Script(
        architect_bible=[bible],
        architect_outline=[{"chapters": [{"ch": c, "summary": f"续写第{c}章"} for c in range(33, 53)]}],
    )
    answers = Answers(
        extract_batch=[fake_batch] * 4,
        extract=[fake_hot_extract] * 15,
        arc_summary=[
            {"summary": "第一卷（1-10章）：旧港初查失踪案。"},
            {"summary": "第二卷（11-20章）：锁定停摆怀表与账册线索。"},
            {"summary": "第三卷（21-30章）：内鬼浮出水面。"},
        ],
    )
    s = make_studio(tmp_path / "long_proj", script, answers, n_chapters=None)
    info = asyncio.run(s.import_project(manuscript=ms_dir))
    assert info["written_ch"] == 32 and info["start_ch"] == 33 and s.n == 52
    # 重新打开不传 n_chapters 的 Studio，自动从数据库恢复 52 章配置
    s_reopened = make_studio(tmp_path / "long_proj", script, answers, n_chapters=None)
    assert s_reopened.n == 52

    assert len(answers.calls["extract_batch"]) == 4   # 1..17 章共 4 个合批请求（5+5+5+2）
    assert len(answers.calls["extract"]) == 15        # 18..32 章共 15 个热区精抽请求
    arcs = s.db.q("SELECT start_ch, end_ch, summary FROM arcs ORDER BY start_ch")
    assert [(r["start_ch"], r["end_ch"]) for r in arcs] == [(1, 10), (11, 20), (21, 30)]

    # 构造第 33 章细纲提及怀表，验证主动召回能从 15 章备注中精准捞出第 20 章的怀表暗码细节，且包含三段十章卷宗摘要
    plan33 = {
        "story_day": 33,
        "scenes": [{"id": "s1", "location": "l_tower", "characters": ["c_shendu"]}],
        "beats": [{"id": "b1", "scene": "s1", "text": "沈渡拆开停摆怀表核对七号暗码", "threads": []}],
    }
    s._save_plan("ch_plan", 33, plan33, approved=1)
    recalled = recall_notes(s, 33, plan33, limit=3)
    assert recalled and recalled[0]["ch"] == 20 and "七号暗码" in recalled[0]["text"]

    pack = build_pack(s, 33)
    assert "第一卷（1-10章）" in pack.text and "第三卷（21-30章）" in pack.text
    assert "怀表暗藏七号暗码机关" in pack.text
    # 再次调用 ensure_arc_summaries 幂等不重算
    assert asyncio.run(ensure_arc_summaries(s, 33)) == 0


def test_outline_only_reimagining_starts_from_chapter_one(tmp_path):
    outline_file = tmp_path / "idea_notes.md"
    outline_file.write_text("旧提纲草稿：双探长在雾港破获钟楼悬案，共两章短篇。", encoding="utf-8")
    bible = json.loads(json.dumps(MYSTERY_BIBLE))
    bible["threads"][0]["payoff_ch"] = 2
    script = Script(
        architect_bible=[bible],
        architect_outline=[{"chapters": [{"ch": 1, "summary": "雨夜发案"}, {"ch": 2, "summary": "钟楼揭秘"}]}],
    )
    s = make_studio(tmp_path / "reimagine", script, Answers())
    info = asyncio.run(s.import_project(outline_doc=outline_file, prompt="节奏紧凑", total_chapters=2))
    assert info["mode"] == "outline" and info["written_ch"] == 0 and info["start_ch"] == 1
    assert s.machine()["state"] == "AWAIT_ONBOARD"
    s.approve("onboard")
    assert asyncio.run(s.step()) == "CH_PLAN"
    assert s.machine()["ch"] == 1
