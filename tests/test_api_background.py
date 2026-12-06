"""会在后台推进状态机的接口必须跑在事件循环里。

launch_background 用 asyncio.create_task；同步的 `def` 端点被 FastAPI 放进线程池执行，那里没有事件循环，
create_task 会抛 RuntimeError → 500（库里的改动已经落盘，后台却没启动）。前端 Live 接线时在
提交审校、确认 Router 任务、执行 Sweep 这三个接口上踩到了它。
"""
import asyncio

import httpx

from helpers import Answers, Script
from novelstudio.api import WorkspaceManager, create_app
from test_gates import HUMAN, PLAN, DRAFT2, at_ch2, run, violation


def post_all(s, calls):
    """在同一个事件循环里依次 POST，并等后台任务跑完（不然测试结束时任务还挂着）。"""
    mgr = WorkspaceManager(s)
    app = create_app(mgr)

    async def go():
        out = []
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            for path, body in calls:
                r = await c.post(path, json=body)
                out.append((r.status_code, r.json() if r.status_code == 200 else r.text))
                for t in list(mgr._tasks.values()):
                    await t
        return out
    return asyncio.run(go()), mgr


def test_review_apply_launches_background(tmp_path):
    script = Script(architect_ch_plan=[PLAN], writer_draft=[DRAFT2], editor=[HUMAN])
    s = at_ch2(tmp_path, script, Answers(constraint_scan=[violation]), "collab")
    assert run(s) == "AWAIT_PLAN"
    s.approve("plan")
    assert run(s) == "AWAIT_HUMAN"
    iid = s.issues(s.machine()["version"], ("human",))[0]["id"]
    (res,), mgr = post_all(s, [("/api/review/apply", {"decisions": {str(iid): "ignore"}})])
    assert res == (200, {"decision": "accept"})
    assert mgr.runner_info()["stage"] in ("done", "failed")    # 后台确实跑过（跑完或因剧本用完而失败都行）


def test_unhandled_error_is_json_with_cors(tmp_path):
    """模型出错这类未捕获的异常：浏览器要能读到 500 和原因，而不是没有跨域头的空响应（Failed to fetch）。"""
    s = at_ch2(tmp_path, Script(), Answers())                  # 剧本是空的：Router 一调模型就失败
    app = create_app(WorkspaceManager(s))

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                     base_url="http://t") as c:
            return await c.post("/api/command", json={"text": "林寒在哪"}, headers={"Origin": "http://localhost:3000"})
    r = asyncio.run(go())
    assert r.status_code == 500 and r.headers.get("access-control-allow-origin")
    assert "router" in r.json()["detail"]


def test_task_confirm_and_impact_sweep_launch_background(tmp_path):
    s = at_ch2(tmp_path, Script(), Answers())
    tid = s.db.x("INSERT INTO tasks(kind, payload, preview, status, created_at) VALUES (?,?,?,?,?)",
                 "adjust_outline", "{}", "测试", "proposed", s.db.clock()).lastrowid
    results, _ = post_all(s, [(f"/api/tasks/{tid}/confirm", {}),
                              ("/api/impact/sweep", {"from_ch": 1, "decisions": {}})])
    assert results[0] == (200, {"ok": True})
    assert results[1][0] == 200 and isinstance(results[1][1]["task_id"], int)
    assert s.db.one("SELECT status FROM tasks WHERE id = ?", tid)["status"] in ("done", "failed")   # 后台执行过
