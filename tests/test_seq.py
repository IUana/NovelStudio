"""P5：故事顺序 seq（D36）。重放、事实区间、「上一章」「最近几章」、影响扫描都按故事顺序，而不是写作顺序（章号）。

要防的 bug：前传写在后面、章号更大。按章号重放时，前传里的「少年」会把第二部的「筑基」关掉，
第二部接着往下写就会看到主角返老还童。
"""
from types import SimpleNamespace

from novelstudio import hierarchy as h
from novelstudio.canon import Canon
from novelstudio.db import DB
from novelstudio.impact import affected_chapters
from novelstudio.scope import view_for
from novelstudio.versions import Chapters


def world(tmp_path):
    """写作顺序：b1 第 1-2 章 → b2 第 3-4 章 → 前传 pre 第 5-6 章 → 外传 ep 第 7 章。
    故事顺序：pre(5,6) → b1(1,2) → b2(3,4) → ep(7)。"""
    db = DB(tmp_path / "studio.db")
    c = Canon(db)
    b2 = h.add_book(db, "第二部")
    pre = h.add_book(db, "前传", before="b1")
    ep = h.add_book(db, "外传", continuity_mode="episodic")
    for ch, vol in ((1, "b1v1"), (2, "b1v1"), (3, f"{b2}v1"), (4, f"{b2}v1"), (5, f"{pre}v1"), (6, f"{pre}v1"),
                    (7, f"{ep}v1")):
        db.x("INSERT INTO chapters(ch, volume_id, disp_no, current, final, summary) VALUES (?,?,?,?,1,?)",
             ch, vol, ch, ch, f"第{ch}章摘要")
    c.add_entity("hero", "character", "林寒")
    c.add_delta(0, "hero", "境界", "set", "凡人", source="bible")
    c.add_delta(3, "hero", "境界", "set", "筑基")
    c.add_delta(5, "hero", "境界", "set", "少年")
    c.replay()
    return db, c, b2, pre, ep


def realm(c, ch):
    return [f["value"] for f in c.state_after(ch, "hero", "境界")]


def test_seq_orders_by_timeline_then_chapter(tmp_path):
    db, c, *_ = world(tmp_path)
    seq = h.story_seq(db)
    assert sorted(range(1, 8), key=seq) == [5, 6, 1, 2, 3, 4, 7]
    assert seq(0) == 0 and seq(-1) == -1                       # 设定集永远在最前


def test_prequel_written_later_does_not_override_sequel(tmp_path):
    """回归：按章号重放时，第 5 章（前传）的「少年」会关掉第 3 章的「筑基」。"""
    db, c, *_ = world(tmp_path)
    shaonian = c.fact(c.db.one("SELECT id FROM deltas WHERE value = '少年'")["id"])
    assert shaonian["to_ch"] == 3                              # 前传的状态被第二部关闭，而不是反过来
    assert c.fact(c.db.one("SELECT id FROM deltas WHERE value = '筑基'")["id"])["to_ch"] is None
    assert realm(c.scoped(view_for(db, 4)), 3) == ["筑基"]     # 写第二部第 4 章：仍是筑基
    assert realm(c.scoped(view_for(db, 6)), 5) == ["少年"]     # 写前传第 6 章：只看到自己的少年
    assert realm(c, 7) == ["筑基"]                             # 作者视角，时间线终点
    assert realm(c, 6) == ["少年"]                             # 作者视角，前传结尾


def test_move_book_replays_and_reorders(tmp_path):
    """把「前传」挪到第二部之后，它就成了后传：少年变成最新状态。时间轴一动必须重放。"""
    db, c, b2, pre, ep = world(tmp_path)
    h.move_book(db, pre, after=b2)
    assert realm(c, 7) == ["少年"]
    assert c.fact(c.db.one("SELECT id FROM deltas WHERE value = '筑基'")["id"])["to_ch"] == 5
    assert realm(c.scoped(view_for(db, 4)), 3) == ["筑基"]     # 第二部看不到时间线更晚的部


def test_assign_chapters_replays_and_tags_facts(tmp_path):
    db, c, b2, pre, ep = world(tmp_path)
    h.assign_chapters(db, f"{b2}v1", [5])                     # 第 5 章改划进第二部：少年排到筑基之后
    assert realm(c, 7) == ["少年"]
    assert db.one("SELECT book_id FROM facts WHERE from_ch = 5")["book_id"] == b2
    assert db.one("SELECT book_id FROM facts WHERE from_ch = 0")["book_id"] == h.DEFAULT_BOOK


def test_prev_chapter_follows_story_order(tmp_path):
    db, c, b2, pre, ep = world(tmp_path)
    assert c.scoped(view_for(db, 3)).prev_ch(3) == 2           # 第二部开头接第一部结尾
    assert c.scoped(view_for(db, 1)).prev_ch(1) == 6           # 第一部开头接（后写的）前传结尾
    assert c.scoped(view_for(db, 5)).prev_ch(5) is None        # 前传开头：时间线上没有更早的

    h.set_active_volume(db, "b1v1")                            # 回头给第一部续写第 8 章
    chapters = Chapters(db)
    chapters.set_current(8, chapters.create(8, [{"text": "第一部续写", "scene": "s1"}]), final=True)
    v8 = c.scoped(view_for(db, 8))
    assert v8.prev_ch(8) == 2                                  # 不是 ch-1 = 7（外传），也不是前传的第 6 章
    assert [r["ch"] for r in v8.final_summaries(8, 3)] == [2, 1, 6]   # 最近的在前：第一部，再往前是前传
    assert c.scoped(view_for(db, 9)).prev_ch(9) == 8           # 第一部再下一章：接第 8 章
    assert c.scoped(view_for(db, 3)).prev_ch(3) == 8           # 第一部变长了，第二部开头改接新的结尾


def test_affected_chapters_follow_story_order(tmp_path):
    db, c, *_ = world(tmp_path)
    studio = SimpleNamespace(canon=c, chapters=Chapters(db))
    assert affected_chapters(studio, 5) == [5, 6, 1, 2, 3, 4, 7]   # 改前传：之后的一切，含章号更小的第一部
    assert affected_chapters(studio, 3) == [3, 4, 7]               # 改第二部：前传和第一部不受影响
    assert affected_chapters(studio, 0) == [5, 6, 1, 2, 3, 4, 7]   # 改设定集：从时间线起点扫


def test_single_book_order_equals_chapter_order(tmp_path):
    """单部项目：seq 与章号同序，重放结果与旧实现逐条一致。"""
    db = DB(tmp_path / "studio.db")
    c = Canon(db)
    for ch in (1, 2, 3):
        db.x("INSERT INTO chapters(ch, final) VALUES (?,1)", ch)
    c.add_entity("a", "character", "甲")
    c.add_delta(0, "a", "境界", "set", "练气", source="bible")
    c.add_delta(2, "a", "境界", "set", "筑基", source="manual")
    c.add_delta(2, "a", "境界", "set", "练气九层")              # 同章：抽取先于手动裁定
    c.add_delta(3, "a", "伤势", "set", "骨裂", "手")
    c.replay()
    legacy = db.q("SELECT d.id FROM deltas d ORDER BY d.ch, CASE d.source WHEN 'bible' THEN 0 "
                  "WHEN 'extract' THEN 1 ELSE 2 END, d.id")
    assert [d["id"] for d in c.live_deltas()] == [r["id"] for r in legacy]
    assert [f["value"] for f in c.state_after(2, "a", "境界")] == ["筑基"]
