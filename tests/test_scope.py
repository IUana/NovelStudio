"""P3：世界视图。前传不剧透后传、episodic 的部互相隔离、配角不外溢；单部项目行为不变；护栏防止绕过视图。"""
import re
from pathlib import Path

from novelstudio import hierarchy as h
from novelstudio.canon import Canon
from novelstudio.db import DB
from novelstudio.scope import view_for

SRC = Path(__file__).resolve().parent.parent / "novelstudio"


def world(tmp_path):
    """b1(第1-2章) → b2(第3-4章, sequential)，前传 pre(第5-6章，最后才写、故事时间最靠前)，
    外传 ep(第7章, episodic，时间轴最后)。"""
    db = DB(tmp_path / "studio.db")
    c = Canon(db)
    b2 = h.add_book(db, "第二部")
    pre = h.add_book(db, "前传", before="b1")
    ep = h.add_book(db, "外传", continuity_mode="episodic")
    for ch, vol in ((1, "b1v1"), (2, "b1v1"), (3, f"{b2}v1"), (4, f"{b2}v1"), (5, f"{pre}v1"), (6, f"{pre}v1"),
                    (7, f"{ep}v1")):
        db.x("INSERT INTO chapters(ch, volume_id, disp_no, final) VALUES (?,?,?,1)", ch, vol, ch)
    c.add_entity("hero", "character", "林寒")                                           # core
    c.add_entity("side1", "character", "苏瑶", scope="book", owner_id="b1")
    c.add_entity("bad2", "character", "黑袍人", scope="book", owner_id=b2)
    c.add_delta(1, "hero", "伤势", "set", "骨裂", "右手")
    c.add_delta(1, "side1", "位置", "set", "城门")
    c.add_delta(3, "hero", "境界", "set", "筑基")
    c.add_delta(3, "bad2", "目标", "set", "夺剑")
    c.add_delta(5, "hero", "境界", "set", "少年")
    c.add_thread("t_b1", "b1 伏笔", 1, 2)
    db.x("UPDATE threads SET book_id = 'b1'")
    c.replay()
    return db, c, b2, pre, ep


def facts(c, ch, cursor):
    v = view_for(c.db, ch)
    return {(f["entity"], f["slot"], f["value"]) for f in c.scoped(v).state_after(cursor)}


def test_sequential_inherits_earlier_books_core_state_not_local_cast(tmp_path):
    db, c, b2, pre, ep = world(tmp_path)
    got = facts(c, 3, 2)                                  # 写第二部第一章
    assert ("hero", "伤势", "骨裂") in got                # core 主角的前作状态继承
    assert ("hero", "境界", "少年") in got                # 时间轴更早的前传也可见（即使它章号更大）
    assert not any(e == "side1" for e, _, _ in got)       # 第一部配角不外溢
    assert c.scoped(view_for(db, 3)).resolve("苏瑶") is None


def test_prequel_cannot_see_later_books(tmp_path):
    db, c, b2, pre, ep = world(tmp_path)
    assert facts(c, 5, 4) == set()                        # 前传开头：后传的骨裂、筑基、配角全看不到
    got = facts(c, 6, 5)
    assert got == {("hero", "境界", "少年")}              # 只看得到自己已发生的内容
    v = view_for(db, 6)
    assert c.scoped(v).mentioned("苏瑶和黑袍人") == []


def test_early_book_sees_prequel_facts_via_timeline(tmp_path):
    db, c, *_ = world(tmp_path)
    assert ("hero", "境界", "少年") in facts(c, 1, 0)     # 补写前传后，第一部也读得到前传的终态


def test_episodic_book_isolates_content_but_core_state_continues(tmp_path):
    """D39：episodic 只隔离各部自己的实体、线索、备注和摘要；core 人物的槽位事实按故事顺序跨部延续。"""
    db, c, b2, pre, ep = world(tmp_path)
    v = view_for(db, 7)
    assert v.mode == "episodic" and v.allowed_books == frozenset()
    assert facts(c, 7, 6) == {("hero", "伤势", "骨裂"), ("hero", "境界", "筑基")}   # 前传的「少年」已被第二部关闭
    assert c.scoped(v).final_summaries(7, 3) == []        # 别部的章节摘要不继承
    sc = c.scoped(v)
    assert sc.entity("hero") is not None                  # 但 core 人物卡可见
    assert sc.entity("side1") is None and sc.entity("bad2") is None
    assert sc.thread_status(6) == {}                      # 别部伏笔也看不到
    assert sc.timeline("bad2") == []


def test_unscoped_canon_is_author_view(tmp_path):
    """无视图 = 作者视角：所有实体都看得到；state_after(ch) 是「故事时间线上第 ch 章结束时」的全局状态（D36）。"""
    db, c, *_ = world(tmp_path)
    assert c.entity("bad2") is not None
    assert {f["value"] for f in c.state_after(6)} == {"少年"}         # 第 6 章是前传结尾，时间线最早
    assert len(c.state_after(7)) >= 4                                 # 时间线终点：各部的状态都在


def test_single_book_view_equals_legacy(tmp_path):
    db = DB(tmp_path / "studio.db")
    c = Canon(db)
    for ch in (1, 2, 3):
        db.x("INSERT INTO chapters(ch, final) VALUES (?,1)", ch)
    c.add_entity("a", "character", "甲")
    c.add_delta(1, "a", "伤势", "set", "骨裂", "手")
    c.add_delta(3, "a", "伤势", "end", None, "手")
    c.replay()
    for ch in range(0, 4):
        legacy = [f["id"] for f in c.state_after(ch)]
        scoped = [f["id"] for f in c.scoped(view_for(db, max(ch + 1, 1))).state_after(ch)]
        assert legacy == scoped


def test_new_chapters_land_in_active_volume(tmp_path):
    db, c, b2, pre, ep = world(tmp_path)
    h.set_active_volume(db, f"{b2}v1")
    from novelstudio.versions import Chapters
    Chapters(db).create(8, [{"text": "正文", "scene": "s1"}])
    assert h.book_of_chapter(db, 8) == b2
    assert db.one("SELECT disp_no FROM chapters WHERE ch = 8")["disp_no"] == 5   # 本卷已有 disp_no 3、4


# ---------- 护栏：模型可见的读取路径必须经过 canon_for(ch) ----------
GUARDED = ("context", "detect", "extract", "writer", "editor", "workers")
RAW = re.compile(r"(FROM|JOIN)\s+(facts|entities|threads)\b")
UNSCOPED_READ = re.compile(r"(studio|self)\.canon\.(state_after|resolve|mentioned|entity|names|timeline|"
                           r"thread_status|threads_due|entities|threads)\(")


def test_guard_end_constraints_only_in_detector():
    """前传终点约束越过视图读取更晚的部（D38），只能给检测器，绝不能进 Writer 的上下文。"""
    users = [p.name for p in SRC.glob("*.py") if "end_constraints(" in p.read_text(encoding="utf-8")]
    assert sorted(users) == ["canon.py", "detect.py"]


def test_guard_no_bypass_of_view():
    bad = []
    for name in GUARDED:
        src = (SRC / f"{name}.py").read_text(encoding="utf-8")
        for pat in (RAW, UNSCOPED_READ):
            bad += [f"{name}.py: {m.group(0)}" for m in pat.finditer(src)]
    assert not bad, "这些读取绕过了世界视图（请改用 studio.canon_for(ch)）：\n" + "\n".join(bad)
