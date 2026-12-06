"""P6：每章审批点进后端（D30–D35）。

人机协作每个审批点都停；自动值守一路放行并留痕；切换在下一个审批点生效；
AWAIT_HUMAN 在自动值守下分情况（修订耗尽 / 问题不降可带问题定稿，Editor 判 human 硬停）；
回灌取消勾选 = 抽取误报，必须给理由，重抽同一章不会把误报带回来。
"""
import asyncio

import httpx
import pytest

from helpers import PLAN, Answers, Script, seeded, write_chapter
from novelstudio import extract as ex
from novelstudio import gates
from novelstudio.api import WorkspaceManager, create_app

CLEAN = {"paragraphs": [{"scene": "s1", "text": "林寒来到黑山脚下，抬头望去。"}]}
MOVE = {"deltas": [{"entity": "c_linhan", "slot": "位置", "op": "set", "value": "l_heishan",
                    "quote": "林寒来到黑山脚下"}], "story_day": 5, "summary": "林寒到了黑山。"}

LIFT = "他右手一抄，拎起三百斤的石锁，苏瑶看呆了。"
DRAFT2 = {"paragraphs": [{"scene": "s1", "text": "清晨，林寒来到演武场。"}, {"scene": "s1", "text": LIFT}]}
TRIAGE = {"issues": [{"from": ["c1"], "action": "patch", "severity": "high", "message": "右手骨裂未愈却提石锁",
                      "proposal": "改成用左手"}]}
HUMAN = {"issues": [{"from": ["c1"], "action": "human", "severity": "high", "message": "要不要让伤提前痊愈？",
                     "proposal": "请作者决定"}]}


def violation(m):
    line = next(l for l in m[1]["content"].splitlines() if "伤势" in l)
    return {"violations": [{"fact_id": int(line[1:].split(" ")[0]), "quote": "拎起三百斤的石锁",
                            "why": "右手骨裂未愈", "severity": "high"}]}


def no_progress(task, messages):
    return {"patches": [{"pid": next(iter(task["targets"])), "text": LIFT + "又放下。"}]}


def at_ch2(tmp_path, script, answers, preset=None):
    s = seeded(tmp_path, script, answers, n_chapters=2, target_chars=20)
    write_chapter(s, 1, [("s1", "林寒右手骨裂，疼得冷汗直流。")], raw={"story_day": 1, "deltas": [
        {"entity": "c_linhan", "slot": "伤势", "key": "右手", "op": "set", "value": "骨裂", "days": 30,
         "quote": "林寒右手骨裂"}]})
    s._set("CH_PLAN", ch=2, round=0, version=None)
    if preset:
        s.set_mode(preset)
    return s


def clean_ch2(tmp_path, preset=None):
    return at_ch2(tmp_path, Script(architect_ch_plan=[PLAN, PLAN], writer_draft=[CLEAN]), Answers(extract=[MOVE]),
                  preset)


def run(s):
    return asyncio.run(s.run_until_blocked())


def approvals(s):
    return [(r["gate"], r["by"], r["preset"]) for r in s.db.q("SELECT * FROM approvals ORDER BY id")]


def test_collab_stops_at_plan_and_canon(tmp_path):
    s = clean_ch2(tmp_path, "collab")
    assert run(s) == "AWAIT_PLAN"
    assert s.db.one("SELECT approved FROM plans WHERE kind = 'ch_plan' AND ch = 2")["approved"] == 0
    assert asyncio.run(s.step()) == "AWAIT_PLAN"              # 没批准就不动
    s.approve("plan")
    assert run(s) == "AWAIT_CANON"
    assert s.chapters.finals() == [1, 2]                       # 正文已定稿，canon 等核准
    assert [d["value"] for d in s.pending_canon()] == ["l_heishan"]
    s.commit_canon([])
    assert run(s) == "DONE"
    assert approvals(s) == [("plan", "human", "collab"), ("canon", "human", "collab")]
    assert gates.auto_gates(s.db, 2, s.chapters.current(2)) == []


def test_autopilot_runs_through_and_records_auto(tmp_path):
    s = clean_ch2(tmp_path, "autopilot")
    assert run(s) == "DONE"
    assert approvals(s) == [("plan", "auto", "autopilot"), ("canon", "auto", "autopilot")]
    assert gates.auto_gates(s.db, 2, s.chapters.current(2)) == ["plan", "canon"]
    assert s.canon.state_after(2, "c_linhan", "位置")[0]["value"] == "l_heishan"


def test_switch_takes_effect_at_next_gate(tmp_path):
    s = clean_ch2(tmp_path, "autopilot")
    assert asyncio.run(s.step()) == "AWAIT_PLAN"               # 自动值守下生成了细纲
    s.set_mode("collab")                                       # 还没离开审批点就切回人机协作
    assert run(s) == "AWAIT_PLAN"                              # 下一个审批点起停下
    s.set_mode("autopilot")
    assert s._can_leave(s.machine())                           # 切到自动：当前停着的审批点立刻可放行
    assert run(s) == "DONE"
    switches = [r["data"] for r in s.db.q("SELECT data FROM log WHERE kind = 'mode_switch' ORDER BY id")]
    assert len(switches) == 3 and '"AWAIT_PLAN"' in switches[1]


def test_replan_regenerates_plan(tmp_path):
    script = Script(architect_ch_plan=[PLAN, {**PLAN, "story_day": 9}])
    s = at_ch2(tmp_path, script, Answers(), "collab")
    assert run(s) == "AWAIT_PLAN"
    s.replan()
    assert run(s) == "AWAIT_PLAN"
    assert len(script.tasks["architect_ch_plan"]) == 2 and s.plan("ch_plan", 2)["story_day"] == 9


def test_replan_with_feedback_goes_to_architect_once(tmp_path):
    """Live 前端「按意见重拟细纲」：意见、逐节拍批注和被退回的那版一起交给 Architect，只用一次。"""
    script = Script(architect_ch_plan=[PLAN, {**PLAN, "story_day": 9}, PLAN])
    s = at_ch2(tmp_path, script, Answers(), "collab")
    assert run(s) == "AWAIT_PLAN"
    s.replan("让苏瑶早点出场", {"b1": "这里太平", "b2": "  "})
    assert run(s) == "AWAIT_PLAN"
    task = script.tasks["architect_ch_plan"][1]
    assert task["author_feedback"] == "让苏瑶早点出场" and task["beat_notes"] == {"b1": "这里太平"}
    assert task["rejected_plan"]["story_day"] == PLAN["story_day"]
    s.replan()                                                 # 不带意见：单纯换一版，上次的意见不再出现
    assert run(s) == "AWAIT_PLAN"
    assert "author_feedback" not in script.tasks["architect_ch_plan"][2]


def test_autopilot_finalizes_with_issues_when_not_decreasing(tmp_path):
    """问题数不降：自动值守带着问题定稿，问题保持 open 供补审（D33）。"""
    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[TRIAGE, TRIAGE],
                    writer_patch=[no_progress])
    s = at_ch2(tmp_path, script, Answers(constraint_scan=[violation, violation]), "autopilot")
    assert run(s) == "DONE"
    vid = s.chapters.current(2)
    assert s.db.one("SELECT status FROM issues WHERE version = ? AND kind = 'continuity'", vid)["status"] == "open"
    human = s.db.one("SELECT * FROM approvals WHERE gate = 'human'")
    assert (human["by"], human["note"]) == ("auto", "not_decreasing")
    assert "human" in gates.auto_gates(s.db, 2, vid)


def test_post_review_clears_auto_mark_and_accepts_leftovers(tmp_path):
    """事后补审（D34）：自动定稿的章补审后不再标「自动定稿」，带问题定稿留下的问题记为已接受，留痕可见；
    补审之后再被自动放行的才重新标出来。没定稿 / 没自动放行的章不能补审。"""
    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[TRIAGE, TRIAGE],
                    writer_patch=[no_progress])
    s = at_ch2(tmp_path, script, Answers(constraint_scan=[violation, violation]), "autopilot")
    assert run(s) == "DONE"
    vid = s.chapters.current(2)
    app = create_app(WorkspaceManager(s))

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            ch2 = (await c.get("/api/snapshot")).json()["chapters"][1]
            assert ch2["auto_gates"] == ["plan", "human", "canon"]
            assert [(a["gate"], a["by"]) for a in ch2["approvals"]] == [("plan", "auto"), ("human", "auto"),
                                                                       ("canon", "auto")]
            assert (await c.post("/api/chapters/1/review")).status_code == 400      # 第 1 章没有自动放行
            r = (await c.post("/api/chapters/2/review")).json()
            assert (r["accepted"], r["gates"]) == (1, ["plan", "human", "canon"])
            ch2 = (await c.get("/api/snapshot")).json()["chapters"][1]
            assert ch2["auto_gates"] == [] and ch2["approvals"][-1]["gate"] == "review"
            assert ch2["approvals"][-1]["by"] == "human" and ch2["open_issues"] == 0
            assert (await c.post("/api/chapters/2/review")).status_code == 400      # 补审过了

    asyncio.run(go())
    assert s.db.one("SELECT status FROM issues WHERE version = ? AND kind = 'continuity'", vid)["status"] == "accepted"
    with s.db.tx():   # 补审之后又被自动放行（如影响修复重新定稿），重新进「自动定稿」名单
        gates.record(s.db, "canon", {"ch": 2, "version": vid}, "auto", "autopilot")
    assert gates.auto_gates(s.db, 2, vid) == ["canon"]


def test_autopilot_hard_stops_on_editor_human(tmp_path):
    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[HUMAN])
    s = at_ch2(tmp_path, script, Answers(constraint_scan=[violation]), "autopilot")
    assert run(s) == "AWAIT_HUMAN"
    assert s.db.get(f"human_reason:2:{s.machine()['version']}") == "editor_human"
    s.decide("accept")                                         # 作者亲手放行
    assert run(s) == "DONE"
    assert s.db.one("SELECT by FROM approvals WHERE gate = 'human'")["by"] == "human"


def test_batch_accepts_editor_human(tmp_path):
    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[HUMAN])
    s = at_ch2(tmp_path, script, Answers(constraint_scan=[violation]), "batch")
    assert run(s) == "DONE"
    assert s.db.one("SELECT status FROM issues WHERE action = 'human'")["status"] == "accepted"


def test_canon_rejection_requires_reason_and_survives_reextract(tmp_path):
    s = clean_ch2(tmp_path, "collab")
    run(s)
    s.approve("plan")
    assert run(s) == "AWAIT_CANON"
    d = s.pending_canon()[0]
    with pytest.raises(ValueError, match="理由"):
        s.commit_canon([{"delta_id": d["id"]}])
    with pytest.raises(ValueError, match="不属于"):
        s.commit_canon([{"delta_id": 99999, "reason": "extract_error"}])
    s.commit_canon([{"delta_id": d["id"], "reason": "extract_error"}])
    row = s.db.one("SELECT * FROM deltas WHERE id = ?", d["id"])
    assert (row["void"], row["rejected_by"], row["reject_reason"]) == (1, "human", "extract_error")
    assert s.canon.state_after(2, "c_linhan", "位置")[0]["value"] == "l_qingyun"
    vid = s.chapters.current(2)
    ex.apply(s, 2, vid, s.db.get(f"extraction:{vid}"))         # 重抽同一章：误报不回来，人工标注保留
    live = s.db.q("SELECT * FROM deltas WHERE ch = 2 AND source = 'extract' AND void = 0")
    assert live == []
    assert s.db.one("SELECT COUNT(*) AS n FROM deltas WHERE rejected_by = 'human'")["n"] == 1
    assert run(s) == "DONE"
    assert s.db.one("SELECT note FROM approvals WHERE gate = 'canon'")["note"] == "取消 1 条"


def test_set_mode_overrides_legacy_switch(tmp_path):
    s = clean_ch2(tmp_path)
    assert s.gate_policy()["preset"] == "classic"              # 从没选过模式：基线行为
    s.db.put("gate_mode", "auto")
    assert s.gate_policy()["preset"] == "autopilot"
    s.set_mode("collab")
    assert s.db.get("gate_mode") is None and s.gate_policy()["preset"] == "collab"
    gates.set_gate(s.db, "plan", "auto")
    assert s.gate_policy() == {"preset": "custom", "gates": {**gates.PRESETS["collab"], "plan": "auto"}}
    with pytest.raises(ValueError):
        s.set_mode("nope")


def test_api_gate_flow(tmp_path):
    s = clean_ch2(tmp_path / "book", "collab")
    mgr = WorkspaceManager(s)
    app = create_app(mgr)

    async def settle():
        t = mgr._tasks.get(mgr.active_id)
        if t:
            await t

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            await c.post("/api/runner/step", json={})
            await settle()
            g = (await c.get("/api/gates")).json()
            assert (g["gate"], g["preset"]) == ("plan", "collab") and g["pending"]["plan"]["scenes"]
            assert (await c.post("/api/gates/canon/commit", json={})).status_code == 400
            edited = {**PLAN, "story_day": 7}
            assert (await c.post("/api/gates/plan/approve", json={"plan": edited})).json()["started"]
            await settle()
            g = (await c.get("/api/gates")).json()
            assert g["gate"] == "canon" and len(g["pending"]["deltas"]) == 1
            assert s.plan("ch_plan", 2)["story_day"] == 7          # 作者改过的细纲落库后才放行
            r = await c.post("/api/mode", json={"preset": "autopilot"})   # 停在回灌时切自动：顺手唤醒
            assert r.json()["preset"] == "autopilot" and r.json()["woke"]
            await settle()
            st = (await c.get("/api/state")).json()
            assert st["machine"]["state"] == "DONE" and st["gate_mode"] == "auto"
            assert st["gates"] == gates.PRESETS["autopilot"]
            assert (await c.get("/api/snapshot")).json()["gates"] == gates.PRESETS["autopilot"]
            chs = (await c.get("/api/chapters")).json()
            assert chs[1]["auto_gates"] == ["canon"]
            assert (await c.post("/api/mode", json={"preset": "nope"})).status_code == 400

    asyncio.run(go())


def test_api_new_project_defaults_to_collab(tmp_path):
    """界面上新建的工程默认人机协作（每个审批点都停）；classic 只留给 CLI 和没选过模式的老工程。"""
    from novelstudio.kernel.llm import FakeLLM

    mgr = WorkspaceManager(root=tmp_path / "shelf", llm_factory=FakeLLM)
    app = create_app(mgr)

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            new = {"idea": "守灯人发现熄灯后灯还多亮一刻钟", "n_chapters": 3, "auto_run": False}
            r = await c.post("/api/projects/create", json={**new, "title": "a"})
            assert r.status_code == 200
            st = (await c.get("/api/state")).json()
            assert st["preset"] == "collab" and st["gates"] == gates.PRESETS["collab"]
            log = mgr.current.db.q("SELECT data FROM log WHERE kind = 'mode_switch'")
            assert len(log) == 1 and '"via": "create"' in log[0]["data"]
            r = await c.post("/api/projects/create", json={**new, "title": "b", "preset": "autopilot"})
            assert (await c.get("/api/state")).json()["preset"] == "autopilot"
            r = await c.post("/api/projects/create", json={**new, "title": "c", "preset": "batch"})
            assert r.status_code == 400                       # 批处理不对界面开放
            assert not (tmp_path / "shelf" / "c").exists()          # 先校验再建库，不留空工程

    asyncio.run(go())


def test_review_wizard_handles_plan_and_canon(tmp_path):
    from novelstudio.review import interactive_review, render_review
    s = clean_ch2(tmp_path, "collab")
    run(s)
    assert "第 2 章细纲" in render_review(s)
    out = []
    assert asyncio.run(interactive_review(s, input_fn=lambda _: "1", output_fn=out.append)) == "approved"
    assert run(s) == "AWAIT_CANON"
    d = s.pending_canon()[0]
    assert f"#{d['id']}" in render_review(s)
    answers = iter([f"#{d['id']}", "x", "u"])                  # 无效理由会被重问
    assert asyncio.run(interactive_review(s, input_fn=lambda _: next(answers), output_fn=out.append)) == "committed"
    assert s.db.one("SELECT reject_reason FROM deltas WHERE id = ?", d["id"])["reject_reason"] == "unimportant"


def test_api_pause_then_resume_restarts_runner(tmp_path):
    """API 下没有常驻 worker：暂停打断连续推进后，「继续」要重新拉起推进器，否则什么也不会发生。"""
    s = clean_ch2(tmp_path / "book", "collab")
    mgr = WorkspaceManager(s)
    app = create_app(mgr)

    async def settle():
        t = mgr._tasks.get(mgr.active_id)
        if t:
            await t

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            assert (await c.post("/api/mode", json={"paused": True})).json()["paused"]
            await c.post("/api/runner/step", json={})
            await settle()
            assert s.machine()["state"] == "CH_PLAN"                 # 暂停中：一步也不走
            assert (await c.get("/api/snapshot")).json()["paused"]
            r = (await c.post("/api/mode", json={"paused": False})).json()
            assert not r["paused"] and r["woke"]
            await settle()
            assert s.machine()["state"] == "AWAIT_PLAN"              # 接着跑到下一个审批点
            r = (await c.post("/api/mode", json={"paused": False})).json()
            assert not r["woke"]                                     # 本来就没暂停：不额外拉起
            await c.post("/api/mode", json={"paused": True})
            r = (await c.post("/api/mode", json={"paused": False})).json()
            assert not r["woke"]                                     # 停在要作者批的审批点：继续也不越过它

    asyncio.run(go())


def test_api_onboard_in_snapshot_and_approve_only_at_gate(tmp_path):
    """接管页 Live 接线：snapshot 带接管信息；导入没跑完（不在 AWAIT_ONBOARD）不能提前确认接管。"""
    import json as _json

    from helpers import make_studio
    from test_ingest_style import MYSTERY_BIBLE

    outline_file = tmp_path / "idea_notes.md"
    outline_file.write_text("旧提纲草稿：双探长在雾港破获钟楼悬案，共两章短篇。", encoding="utf-8")
    bible = _json.loads(_json.dumps(MYSTERY_BIBLE))
    bible["threads"][0]["payoff_ch"] = 2
    script = Script(architect_bible=[bible],
                    architect_outline=[{"chapters": [{"ch": 1, "summary": "雨夜发案"}, {"ch": 2, "summary": "钟楼揭秘"}]}])
    s = make_studio(tmp_path / "reimagine", script, Answers())
    mgr = WorkspaceManager(s)
    app = create_app(mgr)

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            assert (await c.get("/api/snapshot")).json()["onboard"] is None
            r = await c.post("/api/approve/onboard", json={})
            assert r.status_code == 400 and "AWAIT_ONBOARD" in r.json()["detail"]
            assert not s.db.get("onboard_approved")
            await s.import_project(outline_doc=outline_file, prompt="节奏紧凑", total_chapters=2)
            ob = (await c.get("/api/snapshot")).json()["onboard"]
            assert (ob["mode"], ob["written_ch"], ob["start_ch"], ob["n_chapters"], ob["approved"]) == \
                ("outline", 0, 1, 2, False)
            assert (await c.post("/api/approve/onboard", json={})).status_code == 200
            assert (await c.get("/api/snapshot")).json()["onboard"]["approved"] is True

    asyncio.run(go())
