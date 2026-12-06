"""前端 Live 模式的汇总接口 /api/snapshot。

前端拿到的是全部事实区间，「看第 N 章时的状态」自己按 seq 筛；这里断言那条筛法（from_seq ≤ seq(N) < to_seq）
在每一章上都和后端的 state_after(N) 完全一致，包括写在后面、故事上更早的前传。
"""
import asyncio

import httpx

from novelstudio.api import WorkspaceManager, create_app
from test_isolation import world


def get(s, path):
    app = create_app(WorkspaceManager(s))

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            r = await c.get(path)
            assert r.status_code == 200, r.text
            return r.json()
    return asyncio.run(go())


def test_snapshot_shape_and_story_order(tmp_path):
    s, _, _, bid = world(tmp_path)
    snap = get(s, "/api/snapshot")
    for k in ("book_title", "n_chapters", "machine", "preset", "telemetry", "bible", "outline", "approved",
              "entities", "world_rules", "threads", "thread_events", "deltas", "facts", "notes", "chapters",
              "chapter_versions", "seq", "books"):
        assert k in snap, k
    seq = {int(k): v for k, v in snap["seq"].items()}
    assert seq[5] < seq[1] < seq[3] < seq[6]                  # 前传第 5 章写在后面，故事上最早
    chs = {c["ch"]: c for c in snap["chapters"]}
    assert chs[5]["book_id"] == bid["pre"] and chs[6]["book_id"] == bid["ep"]
    assert chs[3]["final"] is True and chs[3]["plan"]["story_day"] == 1 and chs[3]["plan_approved"] is True
    assert [v["id"] for v in chs[3]["versions"]] == [chs[3]["current"]]
    assert snap["chapter_versions"]["3"] == chs[3]["versions"]
    assert [b["id"] for b in snap["books"]] == [bid["pre"], "b1", bid["b2"], bid["ep"]]
    assert snap["approved"] == {"bible": True, "outline": True, "style": True}
    assert {e["id"] for e in snap["entities"]} >= {"c_linhan", "c_aqing", "c_xiaohu"}   # 作者视角：全都在
    assert get(s, "/api/chapters") == snap["chapters"]                                  # 两处同一份逻辑


def test_frontend_seq_filter_matches_backend_state_after(tmp_path):
    s, *_ = world(tmp_path)
    snap = get(s, "/api/snapshot")
    seq = {int(k): v for k, v in snap["seq"].items()}

    def front_state(ch):   # 前端 canonEngine 在 Live 下要用的筛法
        cur = seq[ch]
        return sorted(f["id"] for f in snap["facts"]
                      if f["from_seq"] <= cur and (f["to_seq"] is None or f["to_seq"] > cur))

    for ch in s.chapters.finals():
        assert front_state(ch) == sorted(f["id"] for f in s.canon.state_after(ch)), ch
    by_id = {f["id"]: f for f in snap["facts"]}
    wound = next(f for f in by_id.values() if f["value"] == "【一部伤】")
    assert wound["source_ch"] == 1 and wound["quote"] and "【一部伤】" in wound["text"]


def test_snapshot_only_carries_live_deltas(tmp_path):
    """草稿版本上的增量不进汇总（它们在 /api/versions/{vid} 里），作废的照样带着、标 void。"""
    s, *_ = world(tmp_path)
    draft = s.chapters.patch(s.chapters.current(3), {s.chapters.paragraphs(s.chapters.current(3))[0]["pid"]: "改过"})
    s.canon.add_delta(3, "c_linhan", "位置", "set", "l_heishan", version=draft, quote="改过")
    first = s.db.one("SELECT id FROM deltas WHERE ch = 1 ORDER BY id LIMIT 1")["id"]
    s.canon.void(first, "test")
    snap = get(s, "/api/snapshot")
    assert all(d["version"] != draft for d in snap["deltas"])
    assert next(d for d in snap["deltas"] if d["id"] == first)["void"] == 1
