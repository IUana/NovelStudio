"""context pack 的内容与预算；worker 的契约校验、工具白名单、新 session、只读工具看不到未来。"""
import asyncio
import json

import pytest

from helpers import PLAN, Script, call, seeded, write_chapter
from novelstudio.context import build_pack
from novelstudio.kernel.tools import ToolError
from novelstudio.workers import Role, WorkerError, obj, run_worker

INJURY = [("s1", "林寒右手骨裂，疼得冷汗直流。"), ("s1", "林寒在废墟里捡到一块残玉。")]
INJURY_RAW = {"deltas": [{"entity": "c_linhan", "slot": "伤势", "key": "右手", "op": "set", "value": "骨裂",
                          "days": 30, "quote": "林寒右手骨裂"}],
              "threads": [{"thread": "t_jade", "kind": "plant", "quote": "捡到一块残玉"}]}


def test_pack_has_state_threads_tail_in_priority_order(tmp_path):
    s = seeded(tmp_path)
    write_chapter(s, 1, INJURY, raw=INJURY_RAW)
    s._save_plan("ch_plan", 2, {**PLAN, "story_day": 25}, approved=1)
    pack = build_pack(s, 2)
    names = [x["name"] for x in pack.sections]
    assert names[0] == "本章细纲" and names[1].startswith("登场实体当前状态")
    assert "伤势[右手] = 骨裂（第1章起，至今约 15 天，预计持续 30 天）" in pack.text  # 第1章=第10天，本章=第25天
    assert "t_jade「残玉的来历」：即将回收" in pack.text
    assert "捡到一块残玉" in pack.text                    # 上一章结尾原文
    small = build_pack(s, 2, budget=200)
    assert len(small.text) <= 200 + 10
    assert small.sections[0]["chars"] > 0 and all(x["truncated"] for x in small.sections[1:])


def toy_role(**kw):
    def validate(out, task):
        if out["n"] <= 0:
            raise ToolError("n 必须是正数")
    return Role("writer_draft", "测试角色", "submit_chapter", obj(["n"], n="integer"), validate, **kw)


def test_worker_retries_after_validation_error_and_logs_fresh_sessions(tmp_path):
    script = Script(writer_draft=[{"n": -1}, {"n": 3}, {"n": 5}])
    s = seeded(tmp_path, script=script)
    assert asyncio.run(run_worker(s, toy_role(), {"x": 1}, task_id="t1")) == {"n": 3}
    asyncio.run(run_worker(s, toy_role(), {"x": 1}, task_id="t1"))
    rows = s.db.q("SELECT * FROM sessions ORDER BY id")
    assert [r["ok"] for r in rows] == [1, 1] and rows[0]["path"] != rows[1]["path"]
    log = (tmp_path / "sessions" / "t1-writer_draft-1.jsonl").read_text(encoding="utf-8")
    assert "n 必须是正数" in log                           # 模型看到了校验错误原文


def test_worker_whitelist_and_missing_submit(tmp_path):
    script = Script(writer_draft=[{"tool_calls": [call("x1", "get_fact", fact_id=1)]}, "我写完了，不提交。"])
    s = seeded(tmp_path, script=script)
    with pytest.raises(WorkerError):
        asyncio.run(run_worker(s, toy_role(tools=("lookup_entity",)), {}, task_id="t2"))
    log = (tmp_path / "sessions" / "t2-writer_draft-1.jsonl").read_text(encoding="utf-8")
    assert "未知工具 get_fact" in log                      # 不在白名单里的工具根本不存在
    assert s.db.one("SELECT ok FROM sessions")["ok"] == 0


def test_lookup_entity_cannot_see_the_future(tmp_path):
    s = seeded(tmp_path)
    write_chapter(s, 1, INJURY, raw=INJURY_RAW)
    look = s.toolbox["lookup_entity"]
    assert "骨裂" not in asyncio.run(look.call(name="林寒", ch=0))
    assert "骨裂" in asyncio.run(look.call(name="林师兄", ch=1))
    with pytest.raises(ToolError):
        asyncio.run(look.call(name="路人甲", ch=1))
    fid = s.canon.state_after(1, "c_linhan", "伤势")[0]["id"]
    assert "林寒右手骨裂" in asyncio.run(s.toolbox["get_fact"].call(fact_id=fid))
    assert json.loads(json.dumps(s.toolbox["search_canon"].schema()))["function"]["name"] == "search_canon"