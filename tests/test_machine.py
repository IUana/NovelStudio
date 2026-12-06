"""状态机端到端：审批点、修订闭环收敛、不收敛时停下等人、人工介入、裁决、崩溃恢复、预算。"""
import asyncio
import json

import pytest

from helpers import BIBLE, PLAN, Answers, Script, make_studio, seeded, write_chapter
from novelstudio.llmio import BudgetExceeded

LIFT = "他右手一抄，拎起三百斤的石锁，苏瑶看呆了。"
DRAFT2 = {"paragraphs": [{"scene": "s1", "text": "清晨，林寒来到演武场。"}, {"scene": "s1", "text": LIFT}]}


def violation(m):
    line = next(l for l in m[1]["content"].splitlines() if "伤势" in l)
    return {"violations": [{"fact_id": int(line[1:].split(" ")[0]), "quote": "拎起三百斤的石锁",
                            "why": "右手骨裂未愈", "severity": "high"}]}


def patch_left(task, messages):
    pid = next(p for p, t in task["targets"].items() if "石锁" in t)
    return {"patches": [{"pid": pid, "text": "他左手一抄，拎起三百斤的石锁，苏瑶看呆了。"}]}


TRIAGE = {"issues": [{"from": ["c1"], "action": "patch", "severity": "high", "message": "右手骨裂未愈却提石锁",
                      "proposal": "改成用左手"}]}


def at_chapter_two(tmp_path, script, answers, **kw):
    s = seeded(tmp_path, script, answers, n_chapters=2, target_chars=30, **kw)
    write_chapter(s, 1, [("s1", "林寒右手骨裂，疼得冷汗直流。")], raw={"story_day": 1, "deltas": [
        {"entity": "c_linhan", "slot": "伤势", "key": "右手", "op": "set", "value": "骨裂", "days": 30,
         "quote": "林寒右手骨裂"}]})
    s._set("CH_PLAN", ch=2, round=0, version=None)
    return s


def test_full_pipeline_with_approval_gates(tmp_path):
    plan2 = {**PLAN, "story_day": 5}
    bible = json.loads(json.dumps(BIBLE))
    bad = json.loads(json.dumps(BIBLE))                      # 第一次提交：线索回收章超出全书章数，会被打回
    bible["threads"][0]["payoff_ch"] = 2
    script = Script(
        architect_bible=[bad, bible],
        architect_outline=[{"chapters": [{"ch": 1, "summary": "林寒受伤"}, {"ch": 2, "summary": "林寒养伤"}]}],
        architect_ch_plan=[PLAN, plan2],
        writer_draft=[{"paragraphs": [{"scene": "s1", "text": "演武场上，林寒右手骨裂，苏瑶扶住了他。"}]},
                      {"paragraphs": [{"scene": "s1", "text": "林寒用左手翻着剑谱，苏瑶在一旁煎药。"}]}])
    answers = Answers(extract=[
        {"deltas": [{"entity": "c_linhan", "slot": "伤势", "key": "右手", "op": "set", "value": "骨裂",
                     "quote": "林寒右手骨裂"}], "story_day": 1, "summary": "林寒受伤。"},
        {"deltas": [], "story_day": 5, "summary": "林寒养伤。"}])
    s = make_studio(tmp_path, script, answers, n_chapters=2, target_chars=20)
    s.start("被逐出宗门的少年")
    assert asyncio.run(s.run_until_blocked()) == "AWAIT_BIBLE"
    assert asyncio.run(s.step()) == "AWAIT_BIBLE"           # 没批准就不动
    s.approve("bible")
    assert asyncio.run(s.run_until_blocked()) == "AWAIT_OUTLINE"
    s.approve("outline")
    assert asyncio.run(s.run_until_blocked()) == "DONE"
    assert s.chapters.finals() == [1, 2]
    assert s.canon.state_after(2, "c_linhan", "伤势")[0]["value"] == "骨裂"
    assert len(answers.calls["extract"]) == 2               # 草稿检测时抽过一次，定稿时命中缓存
    ctx = script.tasks["writer_draft"][1]["context"]
    assert "伤势[右手] = 骨裂" in ctx and "林寒受伤。" in ctx  # 第 2 章的 Writer 看到了第 1 章留下的状态和摘要
    paths = [r["path"] for r in s.db.q("SELECT path FROM sessions")]
    assert len(paths) == len(set(paths)) == 6               # 每个任务一个新 session
    assert s.db.one("SELECT COUNT(*) AS n FROM log WHERE kind = 'context_pack'")["n"] == 2


def test_revise_loop_patches_one_paragraph_and_converges(tmp_path):
    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[TRIAGE], writer_patch=[patch_left])
    s = at_chapter_two(tmp_path, script, Answers(constraint_scan=[violation]))
    assert asyncio.run(s.run_until_blocked()) == "DONE"
    v2 = s.chapters.current(2)
    v1 = s.chapters.version(v2)["parent"]
    assert [d["op"] for d in s.chapters.diff(v1, v2)] == ["same", "changed"]
    assert s.db.one("SELECT status FROM issues WHERE version = ?", v1)["status"] == "fixed"
    task = script.tasks["writer_patch"][0]
    assert len(task["targets"]) == 1 and len(task["neighbors"]) == 1   # 只改问题段，邻段只读
    assert "骨裂" in task["issues"][0]["facts"][0]                       # 证据事实一起交给 Writer
    editor_task = script.tasks["editor"][0]
    assert editor_task["candidates"][0]["quote"] == "拎起三百斤的石锁"


def test_stops_for_human_when_issues_do_not_decrease(tmp_path):
    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[TRIAGE, TRIAGE],
                    writer_patch=[lambda t, m: {"patches": [{"pid": next(iter(t["targets"])), "text": LIFT + "又放下。"}]}])
    s = at_chapter_two(tmp_path, script, Answers(constraint_scan=[violation, violation]))
    assert asyncio.run(s.run_until_blocked()) == "AWAIT_HUMAN"
    assert "没有下降" in s.machine()["note"]
    s.decide("accept")
    assert asyncio.run(s.run_until_blocked()) == "DONE"
    statuses = [r["status"] for r in s.db.q("SELECT status FROM issues WHERE ch = 2 AND kind = 'continuity' ORDER BY id")]
    assert statuses == ["unresolved", "accepted"]


def test_human_action_then_manual_edit_and_recheck(tmp_path):
    triage = {"issues": [{"from": ["c1"], "action": "human", "severity": "high", "message": "要不要让伤提前痊愈？",
                          "proposal": "请作者决定"}]}
    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[triage])
    s = at_chapter_two(tmp_path, script, Answers(constraint_scan=[violation]))
    assert asyncio.run(s.run_until_blocked()) == "AWAIT_HUMAN"
    v1 = s.machine()["version"]
    pid = s.chapters.paragraphs(v1)[1]["pid"]
    v2 = asyncio.run(s.edit(2, {pid: "他用左手提起石锁，右手仍吊在胸前。"}))
    assert s.chapters.version(v2)["actor"] == "author"
    assert asyncio.run(s.run_until_blocked()) == "DONE"
    assert s.chapters.current(2) == v2


def test_ruling_resolved_implicitly_writes_end_delta(tmp_path):
    triage = {"issues": [{"from": ["c1"], "action": "human", "message": "伤还没好", "proposal": "作者决定"}]}
    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[triage])
    s = at_chapter_two(tmp_path, script, Answers(constraint_scan=[violation]))
    asyncio.run(s.run_until_blocked())
    issue = s.db.one("SELECT * FROM issues WHERE action = 'human'")
    s.rule(issue["id"], "resolved_implicitly", "第1章与第2章之间已经养好")
    assert s.canon.state_after(1, "c_linhan", "伤势") == []
    d = s.db.one("SELECT * FROM deltas WHERE source = 'ruling'")
    assert (d["ch"], d["op"], d["key"]) == (1, "end", "右手")
    s.decide("recheck")
    assert asyncio.run(s.run_until_blocked()) == "DONE"


def test_crash_mid_step_leaves_no_partial_state(tmp_path):
    def boom(task, messages):
        raise RuntimeError("网络断了")
    script = Script(architect_ch_plan=[PLAN], writer_draft=[boom, DRAFT2], editor=[], writer_patch=[])
    s = at_chapter_two(tmp_path, script, Answers())
    asyncio.run(s.step())                                   # CH_PLAN → AWAIT_PLAN
    asyncio.run(s.step())                                   # AWAIT_PLAN 按基线策略自动放行 → DRAFT
    with pytest.raises(RuntimeError):
        asyncio.run(s.step())
    assert s.machine()["state"] == "DRAFT"
    assert s.db.one("SELECT COUNT(*) AS n FROM versions WHERE ch = 2")["n"] == 0
    assert asyncio.run(s.step()) == "CHECK"                 # 重启后重做这一步
    assert s.db.one("SELECT COUNT(*) AS n FROM versions WHERE ch = 2")["n"] == 1


def test_budget_stops_before_spending(tmp_path):
    s = at_chapter_two(tmp_path, Script(architect_ch_plan=[PLAN]), Answers(), budget_chars=10)
    s.db.x("INSERT INTO llm_calls(purpose, chars_in, chars_out, ts) VALUES ('x', 20, 0, 0)")
    with pytest.raises(BudgetExceeded):
        asyncio.run(s.step())
    assert s.machine()["state"] == "CH_PLAN"


def test_human_only_blocks_blind_revise_until_instructed(tmp_path):
    triage = {"issues": [{"from": ["c1"], "action": "human", "severity": "high", "message": "需要作者二选一",
                          "proposal": "方案A改设定；方案B改成左手"}]}
    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[triage], writer_patch=[patch_left])
    s = at_chapter_two(tmp_path, script, Answers(constraint_scan=[violation]))
    assert asyncio.run(s.run_until_blocked()) == "AWAIT_HUMAN"
    issue = s.db.one("SELECT * FROM issues WHERE action = 'human'")
    with pytest.raises(ValueError, match=f"#{issue['id']}"):
        s.decide("revise")
    # 即便强行写入 decision=revise，状态机也不会在空指令下整章重写
    v1 = s.machine()["version"]
    s.db.put(f"decision:2:{v1}", "revise")
    asyncio.run(s.step())   # AWAIT_HUMAN -> REVISE
    asyncio.run(s.step())   # REVISE 拦截回退 -> AWAIT_HUMAN
    assert s.machine()["state"] == "AWAIT_HUMAN"
    assert s.db.one("SELECT COUNT(*) AS n FROM versions WHERE ch = 2")["n"] == 1

    s.instruct(issue["id"], "采用方案B：改成用左手提石锁")
    s.decide("revise")
    assert asyncio.run(s.run_until_blocked()) == "DONE"
    assert "左手" in s.chapters.text(s.chapters.current(2))


def test_single_issue_accept_keeps_other_patch_issues_fixable(tmp_path):
    def two_violations(m):
        fid = int(next(l for l in m[1]["content"].splitlines() if "伤势" in l)[1:].split(" ")[0])
        gid = int(next(l for l in m[1]["content"].splitlines() if "目标" in l)[1:].split(" ")[0])
        return {"violations": [
            {"fact_id": fid, "quote": "拎起三百斤的石锁", "why": "右手骨裂未愈", "severity": "high"},
            {"fact_id": gid, "quote": "清晨，林寒来到演武场", "why": "是否偏离查案主线", "severity": "medium"},
        ]}

    triage1 = {"issues": [
        {"from": ["c2"], "action": "human", "severity": "medium", "message": "日常练功是否偏离主线需拍板", "proposal": "请决定"},
        {"from": ["c1"], "action": "patch", "severity": "high", "message": "右手骨裂未愈却提石锁", "proposal": "改成左手"},
    ]}
    # 第二轮复检时，单条 accept 的 human 问题已被按 key 抑制，只剩修好后的石锁段（无阻塞候选，不调 Editor）
    def second_scan(m):
        gid = int(next(l for l in m[1]["content"].splitlines() if "目标" in l)[1:].split(" ")[0])
        return {"violations": [{"fact_id": gid, "quote": "清晨，林寒来到演武场", "why": "是否偏离查案主线", "severity": "medium"}]}

    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[triage1], writer_patch=[patch_left])
    s = at_chapter_two(tmp_path, script, Answers(constraint_scan=[two_violations, second_scan]))
    assert asyncio.run(s.run_until_blocked()) == "AWAIT_HUMAN"
    human_issue = s.db.one("SELECT * FROM issues WHERE action = 'human'")
    s.rule(human_issue["id"], "accept", "练功铺垫合理，保留")
    s.decide("revise")
    assert asyncio.run(s.run_until_blocked()) == "DONE"
    assert "左手" in s.chapters.text(s.chapters.current(2))


def test_review_renders_bible_outline_and_human_details(tmp_path):
    from novelstudio.review import brief_waiting, write_review
    bible = json.loads(json.dumps(BIBLE))
    bible["threads"][0]["payoff_ch"] = 2
    triage = {"issues": [{"from": ["c1"], "action": "patch", "severity": "high", "message": "右手骨裂未愈却提石锁",
                          "proposal": "改成左手"}]}
    script = Script(
        architect_bible=[bible],
        architect_outline=[{"chapters": [{"ch": 1, "summary": "林寒受伤"}, {"ch": 2, "summary": "林寒练功"}]}],
        architect_ch_plan=[PLAN, {**PLAN, "story_day": 5}],
        writer_draft=[{"paragraphs": [{"scene": "s1", "text": "演武场上，林寒右手骨裂，苏瑶扶住了他。"}]}, DRAFT2],
        editor=[triage, triage],
        writer_patch=[lambda t, m: {"patches": [{"pid": next(iter(t["targets"])), "text": LIFT + "又放下。"}]}],
    )
    answers = Answers(
        extract=[{"deltas": [{"entity": "c_linhan", "slot": "伤势", "key": "右手", "op": "set", "value": "骨裂",
                              "quote": "林寒右手骨裂"}], "story_day": 1, "summary": "林寒受伤。"}],
        constraint_scan=[{}, violation, violation],
    )
    s = make_studio(tmp_path, script, answers, n_chapters=2, target_chars=25)
    s.start("被逐出宗门的少年")

    assert asyncio.run(s.run_until_blocked()) == "AWAIT_BIBLE"
    md_bible = write_review(s).read_text(encoding="utf-8")
    assert "《逐火》" in md_bible and "review" in md_bible and "逐火" in brief_waiting(s)

    s.approve("bible")
    assert asyncio.run(s.run_until_blocked()) == "AWAIT_OUTLINE"
    md_outline = write_review(s).read_text(encoding="utf-8")
    assert "第 1 章" in md_outline and "review" in md_outline

    s.approve("outline")
    assert asyncio.run(s.run_until_blocked()) == "AWAIT_HUMAN"
    md_human = write_review(s).read_text(encoding="utf-8")
    assert "上轮修订轨迹" in md_human and "右手骨裂未愈却提石锁" in md_human
    assert "关联 Canon 事实" in md_human and "草稿原文片段" in md_human
    assert "review" in md_human and "decide " not in md_human and "rule " not in md_human


def test_interactive_review_bible_and_outline_feedback(tmp_path):
    from novelstudio.review import interactive_review
    bible1 = json.loads(json.dumps(BIBLE))
    bible1["threads"][0]["payoff_ch"] = 2
    bible2 = json.loads(json.dumps(bible1))
    bible2["title"] = "逐霜录"
    out1 = {"chapters": [{"ch": 1, "summary": "旧第一幕"}, {"ch": 2, "summary": "旧第二幕"}]}
    out2 = {"chapters": [{"ch": 1, "summary": "雨夜逐出山门"}, {"ch": 2, "summary": "乌骨集求医"}]}
    script = Script(architect_bible=[bible1, bible2], architect_outline=[out1, out2])
    s = make_studio(tmp_path, script, Answers(), n_chapters=2, target_chars=25)
    s.start("被逐出宗门的少年")

    assert asyncio.run(s.run_until_blocked()) == "AWAIT_BIBLE"
    inputs = iter(["书名改成逐霜录", "1"])
    logs = []
    assert asyncio.run(interactive_review(s, input_fn=lambda _: next(inputs), output_fn=logs.append)) == "approved"
    assert s.plan("bible")["title"] == "逐霜录"
    assert script.tasks["architect_bible"][1]["author_feedback"] == "书名改成逐霜录"

    assert asyncio.run(s.run_until_blocked()) == "AWAIT_OUTLINE"
    inputs = iter(["2", "第一章改成雨夜逐出山门", "1"])
    assert asyncio.run(interactive_review(s, input_fn=lambda _: next(inputs), output_fn=logs.append)) == "approved"
    assert s.plan("outline")["chapters"][0]["summary"] == "雨夜逐出山门"


def test_interactive_review_repropose_canon_ops_and_multi_pid_unlock(tmp_path):
    from novelstudio.review import interactive_review

    def two_violations(m):
        fid = int(next(l for l in m[1]["content"].splitlines() if "伤势" in l)[1:].split(" ")[0])
        gid = int(next(l for l in m[1]["content"].splitlines() if "目标" in l)[1:].split(" ")[0])
        return {"violations": [
            {"fact_id": fid, "quote": "拎起三百斤的石锁", "why": "右手骨裂未愈", "severity": "high"},
            {"fact_id": gid, "quote": "清晨，林寒来到演武场", "why": "苏瑶为何早早在场知情", "severity": "low"},
        ]}

    # Issue 1 方案正文提到了 p002-001 和 p002-002（自动合并解锁两段）；Issue 2 默认方案是不改正文、补一条苏瑶的已知信息设定
    triage1 = {"issues": [
        {"from": ["c1"], "action": "patch", "severity": "high", "message": "右手骨裂未愈却提石锁",
         "proposal": "连同 p002-001 铺垫一起改，把 p002-002 改成左手提石锁"},
        {"from": ["c2"], "action": "human", "edit_mode": "none", "severity": "low", "message": "苏瑶缺知情依据",
         "proposal": "正文保留不改，在设定表补登苏瑶已知林寒伤情",
         "alt": "或者删掉苏瑶在场的描写",
         "canon_ops": [{"op": "set", "ch": 0, "entity": "苏瑶", "slot": "已知信息", "key": "injury", "value": "目睹林寒演武受伤"}]},
    ]}
    reproposed = {
        "edit_mode": "patch",
        "target_pids": ["p002-001", "p002-002"],
        "proposal": "按作者意见：p002-001 写林寒吊着右臂入场，p002-002 写单凭左手拎起石锁",
        "canon_ops": [],
    }

    def patch_both(task, messages):
        assert sorted(task["targets"]) == ["p002-001", "p002-002"]
        return {"patches": [
            {"pid": "p002-001", "text": "清晨，林寒吊着右臂来到演武场。"},
            {"pid": "p002-002", "text": "他单凭左手一抄，拎起三百斤的石锁，苏瑶看呆了。"},
        ]}

    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[triage1],
                    editor_repropose=[reproposed], writer_patch=[patch_both])
    s = at_chapter_two(tmp_path, script, Answers(constraint_scan=[two_violations, {}]))
    s._set("DRAFT", ch=2, round=0, version=None)
    s._save_plan("ch_plan", 2, PLAN, approved=1)
    asyncio.run(s.step())   # DRAFT -> CHECK
    asyncio.run(s.step())   # CHECK -> AWAIT_HUMAN (因为有 human 问题)
    assert s.machine()["state"] == "AWAIT_HUMAN"

    # 问题1（high）：先直接输自然语言让 Editor 重出方案，再点 1 同意；问题2（low）：点 1 采纳补设定方案；汇总回车确认
    inputs = iter(["第一段也加上吊着右臂的铺垫", "1", "1", ""])
    logs = []
    overall = asyncio.run(interactive_review(s, input_fn=lambda _: next(inputs), output_fn=logs.append))
    assert overall == "revise"
    # Canon 设定变更已即时写入并重放
    secret = s.canon.state_after(0, "c_suyao", "已知信息")
    assert len(secret) == 1 and secret[0]["value"] == "目睹林寒演武受伤"

    assert asyncio.run(s.run_until_blocked()) == "DONE"
    final_text = s.chapters.text(s.chapters.current(2))
    assert "吊着右臂" in final_text and "单凭左手" in final_text


def test_interactive_review_skip_remaining_and_single_post_check(tmp_path):
    from novelstudio.review import interactive_review
    triage = {"issues": [
        {"from": ["c1"], "action": "patch", "severity": "high", "message": "问题一", "proposal": "改左手"},
    ]}
    # Writer 没改好，人工审阅拍板后的复检只跑 1 轮就停回 AWAIT_HUMAN（不再多轮空转）
    bad_patch = lambda t, m: {"patches": [{"pid": next(iter(t["targets"])), "text": LIFT + "未改好。"}]}
    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[triage, triage, triage],
                    writer_patch=[bad_patch, bad_patch])
    s = at_chapter_two(tmp_path, script, Answers(constraint_scan=[violation, violation, violation]))
    assert asyncio.run(s.run_until_blocked()) == "AWAIT_HUMAN"

    # 第一次审阅：点 1 同意方案并提交 -> Writer 改 1 次 -> 复检发现仍未修好 -> 立即停回 AWAIT_HUMAN（仅新增 1 个版本）
    v_before = s.machine()["version"]
    inputs = iter(["1", "1"])
    assert asyncio.run(interactive_review(s, input_fn=lambda _: next(inputs), output_fn=lambda _: None)) == "revise"
    assert asyncio.run(s.run_until_blocked()) == "AWAIT_HUMAN"
    assert s.machine()["version"] == v_before + 1

    # 第二次审阅：直接按 4 忽略所有剩余问题 -> 定稿完成
    inputs2 = iter(["4", ""])
    assert asyncio.run(interactive_review(s, input_fn=lambda _: next(inputs2), output_fn=lambda _: None)) == "accept"
    assert asyncio.run(s.run_until_blocked()) == "DONE"


def test_ch_plan_passes_entities_resolves_names_and_lists_candidates_on_error(tmp_path):
    bad_plan = {"story_day": 5,
                "scenes": [{"id": "s1", "location": "山道·石桥岔口", "characters": ["林寒", "苏瑶"]}],
                "beats": [{"id": "b1", "scene": "s1", "text": "石桥交手", "threads": []}]}
    good_plan = {"story_day": 5,
                 "scenes": [{"id": "s1", "location": "青云宗", "characters": ["林师兄", "苏瑶"]}],
                 "beats": [{"id": "b1", "scene": "s1", "text": "石桥交手", "threads": []}]}
    script = Script(architect_ch_plan=[bad_plan, good_plan])
    s = at_chapter_two(tmp_path, script, Answers())
    assert asyncio.run(s.step()) == "AWAIT_PLAN"
    # 任务输入直接包含合法地点和人物列表
    sent_task = script.tasks["architect_ch_plan"][0]
    assert any(loc["id"] == "l_qingyun" for loc in sent_task["locations"])
    assert any(ch["id"] == "c_linhan" for ch in sent_task["characters"])
    # 第一次失败报错里列出了候选地点 id，第二次用中文名/别名提交自动归一为标准 id
    log_text = (tmp_path / "sessions" / "ch2-plan-architect_ch_plan-1.jsonl").read_text(encoding="utf-8")
    assert "l_qingyun(青云宗)" in log_text
    saved = s.plan("ch_plan", 2)
    assert saved["scenes"][0]["location"] == "l_qingyun"
    assert saved["scenes"][0]["characters"] == ["c_linhan", "c_suyao"]


def test_editor_handles_missing_message_bracket_slot_and_schema_guard(tmp_path):
    # 复现真实运行里的三类模型抖动：
    # 1) submit 漏填必填字段（如缺 from）被通用 check_schema 拦成 ToolError 而非 KeyError；
    # 2) patch 条目省略 message 时自动回退到候选的 message；
    # 3) canon_ops 写成 "伤势[右手]" 时自动拆分为 slot="伤势", key="右手"，且拒收把 canon_ops 挂在非 human 条目上。
    bad_missing_from = {"issues": [{"action": "patch", "proposal": "改左手"}]}
    bad_patch_with_ops = {"issues": [{"from": ["c1"], "action": "patch", "proposal": "改左手",
                                      "canon_ops": [{"op": "end", "ch": 1, "entity": "c_linhan", "slot": "伤势[右手]"}]}]}
    good_no_msg = {"issues": [{"from": ["c1"], "action": "human", "edit_mode": "none", "proposal": "其实第1章末已痊愈",
                               "canon_ops": [{"op": "end", "ch": 1, "entity": "c_linhan", "slot": "伤势[右手]"}]}]}
    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2],
                    editor=[bad_missing_from, bad_patch_with_ops, good_no_msg])
    s = at_chapter_two(tmp_path, script, Answers(constraint_scan=[violation]))
    assert asyncio.run(s.run_until_blocked()) == "AWAIT_HUMAN"
    row = s.db.one("SELECT * FROM issues WHERE version = ?", s.machine()["version"])
    assert "右手骨裂未愈" in row["message"]
    ops = json.loads(row["canon_ops"])
    assert ops == [{"op": "end", "ch": 1, "entity": "c_linhan", "slot": "伤势", "key": "右手", "value": None}]


def test_export_whole_book_md_txt_and_split(tmp_path):
    s = seeded(tmp_path)
    with pytest.raises(ValueError, match="没有可导出的定稿章节"):
        s.export()
    s._save_plan("outline", 0, {"chapters": [
        {"ch": 1, "title": "戒律台", "summary": "一"},
        {"ch": 2, "title": "塌庙夜雨", "summary": "二"},
        {"ch": 3, "title": "霜叶坡", "summary": "三"},
    ]}, approved=1)
    write_chapter(s, 1, [("s1", "演武场上剑光一闪。"), ("s1", "林寒右手骨裂。")])
    write_chapter(s, 2, [("s1", "夜雨敲打塌庙破瓦。")])
    write_chapter(s, 3, [("s1", "未定稿的第三章草稿。")], final=False)

    # 1) 默认整本 Markdown（只含定稿 1–2 章）
    md_info = s.export()
    assert md_info["path"] == tmp_path / "逐火.md" and md_info["chapters"] == 2
    md_text = md_info["path"].read_text(encoding="utf-8")
    assert md_text.startswith("# 《逐火》") and "## 第1章 戒律台" in md_text and "未定稿" not in md_text

    # 2) 按 --out 后缀自动推断 txt，带全角缩进，且支持 --draft 附带未定稿章
    txt_out = tmp_path / "out" / "逐火全文.txt"
    txt_info = s.export(txt_out, include_draft=True)
    assert txt_info["format"] == "txt" and txt_info["chapters"] == 3
    txt = txt_out.read_text(encoding="utf-8")
    assert "\u3000\u3000演武场上剑光一闪。" in txt and "第3章 霜叶坡（草稿）" in txt

    # 3) 按章拆分导出
    sp_info = s.export(fmt="md", split=True)
    files = sorted(p.name for p in sp_info["path"].iterdir())
    assert files == ["001_戒律台.md", "002_塌庙夜雨.md"]
    assert (sp_info["path"] / "001_戒律台.md").read_text(encoding="utf-8").startswith("# 第1章 戒律台\n\n")


def test_canon_op_value_drops_copied_fact_annotation(tmp_path):
    """Editor 照抄 canon.describe 的「（第0章起…）」标注时，补登的事实值里不能带上它。"""
    from novelstudio.editor import validate_canon_ops

    s = seeded(tmp_path)
    ops = validate_canon_ops([
        {"op": "set", "ch": 0, "entity": "c_suyao", "slot": "已知信息", "key": "灯火",
         "value": "见过船坞灯火，亮一刻钟就灭（第0章起）（第0章起，至今约 1 天）"},
        {"op": "set", "ch": 0, "entity": "c_suyao", "slot": "目标", "value": "查清（第三条）线索；"},
    ], s, 2)
    assert [o["value"] for o in ops] == ["见过船坞灯火，亮一刻钟就灭", "查清（第三条）线索"]
