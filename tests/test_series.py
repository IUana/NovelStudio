"""P7：多部连载（D37–D42）。

一部写完 → 没收的 book 级线索必须先处理 → 新开一部走一轮 OUTLINE / AWAIT_OUTLINE（分卷、引入配角、本部线索）
→ 新部的 Writer 看到前作的部摘要和本部前几卷的卷摘要，看不到没引入的别部配角；
前传写到越过后传开头的状态时，检测器报 blocking（D38）。
"""
import asyncio
import json

import pytest

from helpers import PLAN, Answers, Script, seeded, write_chapter
from novelstudio import hierarchy as h
from novelstudio.detect import endstate_checks

DRAFT = {"paragraphs": [{"scene": "s1", "text": "林寒与苏瑶在青云宗练剑。"}]}
OUT2 = {"chapters": [{"ch": 3, "summary": "林寒重回青云宗"}, {"ch": 4, "summary": "旧友小七来投"}],
        "volumes": [{"title": "上", "from_ch": 3, "to_ch": 3}, {"title": "下", "from_ch": 4, "to_ch": 4}],
        "cast_import": ["c_xiaoqi"],
        "threads": [{"id": "t_b2", "title": "第二部的谜", "plant_ch": 3, "payoff_ch": 4}]}


def book_one_done(tmp_path, script=None, answers=None):
    """第一部两章写完：c_xiaoqi 是第一部的配角（scope=book），c_other 是不会被引入的配角。"""
    s = seeded(tmp_path, script, answers, n_chapters=2, target_chars=20)
    s.canon.add_entity("c_xiaoqi", "character", "小七", tier="minor", scope="book", owner_id="b1")
    s.canon.add_entity("c_other", "character", "路人甲", tier="minor", scope="book", owner_id="b1")
    write_chapter(s, 1, [("s1", "小七守在山门口，路人甲在一旁卖茶。")], raw={"deltas": [
        {"entity": "c_xiaoqi", "slot": "位置", "op": "set", "value": "l_qingyun", "quote": "小七守在山门口"},
        {"entity": "c_other", "slot": "目标", "op": "set", "value": "卖完今天的茶", "quote": "路人甲在一旁卖茶"}]})
    v2 = write_chapter(s, 2, [("s1", "林寒下山。")])
    s._set("NEXT", ch=2, round=0, version=v2)
    assert asyncio.run(s.step()) == "DONE"
    return s


def test_book_end_requires_open_threads_resolved(tmp_path):
    s = book_one_done(tmp_path)
    issue = s.db.one("SELECT * FROM issues WHERE kind = 'thread_end'")
    assert issue["key"] == "thread_end:t_jade" and issue["status"] == "open"   # 设定集里的线索没在本部收
    with pytest.raises(ValueError, match="残玉的来历"):
        s.start_book("第二部", 2)
    s.promote_thread("t_jade", payoff_book=None)
    assert s.db.one("SELECT status FROM issues WHERE id = ?", issue["id"])["status"] == "ruled"
    bid = s.start_book("第二部", 2, brief="林寒重回宗门")
    assert s.machine()["state"] == "OUTLINE" and s.book_range(bid) == (3, 4)
    assert s.book_range("b1") == (1, 2)                    # 老项目的第一部补上了范围


def test_second_book_plans_imports_cast_and_sees_layered_history(tmp_path):
    bad = {**OUT2, "cast_import": ["c_nobody"]}
    script = Script(architect_outline=[bad, OUT2], architect_ch_plan=[PLAN, PLAN], writer_draft=[DRAFT, DRAFT])
    s = book_one_done(tmp_path, script, Answers())
    s.close_thread("t_jade")
    s.start_book("第二部", 2, brief="林寒重回宗门")
    assert asyncio.run(s.run_until_blocked()) == "AWAIT_OUTLINE"
    task = script.tasks["architect_outline"][0]
    assert task["from_ch"] == 3 and task["n_chapters"] == 4 and task["book"]["brief"] == "林寒重回宗门"
    assert {c["id"] for c in task["cast_candidates"]} == {"c_xiaoqi", "c_other"}
    assert any("分层前情提要" in line for line in task["previous_books"])   # 前作的部摘要
    assert any("林寒" in line for line in task["state_at_start"])
    assert [c["ch"] for c in s.plan("outline")["chapters"]] == [1, 2, 3, 4]  # 并进全书粗纲，第一部保留

    s.approve("outline")
    assert asyncio.run(s.run_until_blocked()) == "DONE"
    assert s.chapters.finals() == [1, 2, 3, 4]
    assert (h.book_of_chapter(s.db, 3), h.volume_for_ch(s.db, 3), h.volume_for_ch(s.db, 4)) == ("b2", "b2v1", "b2v2")
    assert s.db.one("SELECT book_id FROM threads WHERE id = 't_b2'")["book_id"] == "b2"

    c3 = s.canon_for(3)
    assert c3.entity("c_xiaoqi") is not None and c3.entity("c_other") is None          # 只有引入的配角可见
    assert [f["value"] for f in c3.state_after(2, "c_xiaoqi", "位置")] == ["l_qingyun"]  # 带着最近状态回归
    assert c3.resolve("路人甲") is None

    ctx4 = script.tasks["writer_draft"][1]["context"]
    assert "前作《b1》：（分层前情提要）" in ctx4 and "本部第1卷《上》：（分层前情提要）" in ctx4
    assert "路人甲" not in ctx4
    arcs3 = script.tasks["architect_ch_plan"][0]["arcs"]
    assert any(a.startswith("前作") for a in arcs3)
    assert s.db.one("SELECT COUNT(*) AS n FROM issues WHERE kind = 'thread_end'")["n"] == 2   # t_jade 已处理、t_b2 新开


def test_layer_summary_regenerates_when_source_changes(tmp_path):
    script = Script(architect_outline=[OUT2], architect_ch_plan=[PLAN], writer_draft=[DRAFT])
    answers = Answers(layer_summary=[{"summary": "旧提要"}, {"summary": "新提要"}])
    s = book_one_done(tmp_path, script, answers)
    s.close_thread("t_jade")
    s.start_book("第二部", 2)
    asyncio.run(s.run_until_blocked())
    assert s.db.one("SELECT body FROM snapshots WHERE level = 'book'")["body"] == "旧提要"
    s.db.x("UPDATE chapters SET summary = '第一章改过了' WHERE ch = 1")    # 下层变了
    from novelstudio.context import ensure_summaries, history_lines
    assert any("旧提要" in line for line in history_lines(s, 3))             # 只读路径先用旧的，但标 stale
    assert s.db.one("SELECT stale FROM snapshots WHERE level = 'book'")["stale"] == 1
    asyncio.run(ensure_summaries(s, 3))
    row = s.db.one("SELECT body, stale FROM snapshots WHERE level = 'book'")
    assert (row["body"], row["stale"]) == ("新提要", 0)


def test_episodic_book_gets_no_previous_book_summary(tmp_path):
    script = Script(architect_outline=[{k: v for k, v in OUT2.items() if k != "cast_import"}])
    s = book_one_done(tmp_path, script, Answers())
    s.close_thread("t_jade")
    s.start_book("外传", 2, continuity_mode="episodic")
    asyncio.run(s.run_until_blocked())
    task = script.tasks["architect_outline"][0]
    assert task["previous_books"] == []
    assert any("林寒" in line for line in task["state_at_start"])   # core 主角的状态仍然延续（D39）


def test_prequel_end_constraints(tmp_path):
    """前传写在后面、时间线在前（D38）：设定集描述的是第一部开头（练气三层），第一部第 1 章林寒筑基。
    前传里林寒不能到筑基以上，也不能死；前传自己看不到第一部的筑基。"""
    s = seeded(tmp_path, n_chapters=1, target_chars=20)
    write_chapter(s, 1, [("s1", "林寒一举筑基。")], raw={"deltas": [
        {"entity": "c_linhan", "slot": "境界", "op": "set", "value": "筑基", "quote": "林寒一举筑基"}]})
    s._set("DONE", ch=1)
    s.close_thread("t_jade")
    s.start_book("前传", 1, before="b1")
    pre = s.canon_for(2)
    assert [f["value"] for f in pre.state_after(1, "c_linhan", "境界")] == ["练气三层"]   # 看不到后传的筑基

    def draft(slot, value):
        return {"deltas": [{"entity": "c_linhan", "slot": slot, "op": "set", "value": value, "key": "",
                            "quote": "q", "pid": "p1"}]}
    assert endstate_checks(pre, draft("境界", "练气九层")) == []
    hits = endstate_checks(pre, draft("境界", "金丹"))
    assert len(hits) == 1 and hits[0].blocking and "练气三层" in hits[0].message
    assert endstate_checks(pre, draft("生死", "死亡"))[0].source == "rule:endstate"   # 后传里他还在
    assert endstate_checks(s.canon_for(1), draft("境界", "金丹")) == []                # 第一部之后没有更晚的部


def test_start_book_only_when_done(tmp_path):
    s = seeded(tmp_path, n_chapters=2)
    s._set("CH_PLAN", ch=1)
    with pytest.raises(ValueError, match="还没写完"):
        s.start_book("第二部", 3)
    assert json.dumps(h.book(s.db, "b1")["first_ch"]) == "null"


def test_api_and_review_for_new_book(tmp_path):
    import httpx
    from novelstudio.api import WorkspaceManager, create_app
    from novelstudio.review import render_review
    script = Script(architect_outline=[OUT2])
    s = book_one_done(tmp_path / "proj", script, Answers())
    mgr = WorkspaceManager(s)
    app = create_app(mgr)

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            books = (await c.get("/api/books")).json()
            assert [t["id"] for t in books[0]["open_threads"]] == ["t_jade"]
            r = await c.post("/api/books/start", json={"title": "第二部", "n_chapters": 2})
            assert r.status_code == 400 and "残玉" in r.json()["detail"]
            assert (await c.post("/api/threads/t_jade/close", json={})).status_code == 200
            r = await c.post("/api/books/start", json={"title": "第二部", "n_chapters": 2})
            assert r.json()["book_id"] == "b2"
            await mgr._tasks[mgr.active_id]
            books = (await c.get("/api/books")).json()
            assert [(b["id"], b["first_ch"], b["last_ch"], b["active"]) for b in books] == \
                [("b1", 1, 2, False), ("b2", 3, 4, True)]
            assert books[0]["outline"] is None                      # 第一部没有本部粗纲附加信息
            assert books[1]["outline"] == {"cast_import": ["c_xiaoqi"], "approved": False,
                                           "threads": [{"id": "t_b2", "title": "第二部的谜", "scope": "book"}]}
            assert (await c.get("/api/snapshot")).json()["books"][1]["outline"]["cast_import"] == ["c_xiaoqi"]

    asyncio.run(go())
    assert s.machine()["state"] == "AWAIT_OUTLINE"
    text = render_review(s)
    assert "《第二部》粗纲审阅（第 3–4 章" in text and "`c_xiaoqi` 小七" in text and "`t_b2`" in text
    # 第二部的粗纲放行时状态机停在第 2 章：留痕归到第二部，不混进第 2 章的章节留痕
    from novelstudio.snapshot import snapshot
    s.approve("outline")
    asyncio.run(s.step())
    snap = snapshot(s)
    assert [(a["gate"], a["ch"], a["book_id"]) for a in snap["book_approvals"]] == [("outline", 2, "b2")]
    assert all(a["gate"] != "outline" for a in snap["chapters"][1]["approvals"])
