"""P2：层级结构与迁移。旧库自动变成「隐式单部单卷」；时间轴相对插入；story_time 派生。"""
import sqlite3

import pytest

from novelstudio import hierarchy as h
from novelstudio.db import DB, SCHEMA


def legacy_db(path):
    """用旧 schema（不含任何层级列）造一个已有数据的老库。"""
    c = sqlite3.connect(path)
    c.executescript(SCHEMA)
    c.execute("INSERT INTO chapters(ch, current, final, story_day, summary) VALUES (1, 1, 1, 3, 's1')")
    c.execute("INSERT INTO chapters(ch, current, final, story_day, summary) VALUES (2, 2, 1, NULL, 's2')")
    c.execute("INSERT INTO entities(id, kind, name) VALUES ('c_a', 'character', '甲')")
    c.execute("INSERT INTO facts(entity, slot, key, value, from_ch) VALUES ('c_a', '伤势', '手', '骨裂', 1)")
    c.commit()
    c.close()


def test_legacy_db_migrates_to_implicit_single_book(tmp_path):
    legacy_db(tmp_path / "studio.db")
    db = DB(tmp_path / "studio.db")
    assert [r["id"] for r in db.q("SELECT id FROM books")] == [h.DEFAULT_BOOK]
    assert [r["id"] for r in db.q("SELECT id FROM volumes")] == [h.DEFAULT_VOLUME]
    rows = {r["ch"]: r for r in db.q("SELECT * FROM chapters")}
    assert rows[1]["volume_id"] == h.DEFAULT_VOLUME and rows[1]["disp_no"] == 1
    assert rows[1]["story_time"] == 1 * h.STORY_TIME_UNIT + 3
    assert rows[2]["story_time"] is None                      # 没有 story_day 就没有故事时间
    assert db.one("SELECT scope FROM entities")["scope"] == "core"      # 旧实体视为系列共享
    assert db.one("SELECT book_id FROM facts")["book_id"] == h.DEFAULT_BOOK
    assert h.book_of_chapter(db, 1) == h.DEFAULT_BOOK


def test_migration_is_idempotent(tmp_path):
    legacy_db(tmp_path / "studio.db")
    DB(tmp_path / "studio.db")
    db = DB(tmp_path / "studio.db")
    assert db.one("SELECT COUNT(*) AS n FROM books")["n"] == 1
    assert db.one("SELECT COUNT(*) AS n FROM volumes")["n"] == 1


def test_old_style_inserts_land_in_default_volume(tmp_path):
    db = DB(tmp_path / "studio.db")
    db.x("INSERT INTO chapters(ch, current) VALUES (7, 1)")   # 旧代码不认识新列
    assert db.one("SELECT volume_id FROM chapters WHERE ch = 7")["volume_id"] == h.DEFAULT_VOLUME


def test_timeline_relative_placement(tmp_path):
    db = DB(tmp_path / "studio.db")
    b2 = h.add_book(db, "第二部")
    b3 = h.add_book(db, "第三部", continuity_mode="episodic")
    assert h._timeline(db) == ["b1", b2, b3]
    pre = h.add_book(db, "前传", before="b1")                 # 写作顺序最后，故事时间最前
    assert h._timeline(db) == [pre, "b1", b2, b3]
    assert db.one("SELECT seq FROM books WHERE id = ?", pre)["seq"] == 4
    h.move_book(db, b3, after="b1")
    assert h._timeline(db) == [pre, "b1", b3, b2]
    assert [r["timeline_order"] for r in db.q("SELECT timeline_order FROM books ORDER BY timeline_order")] == [1, 2, 3, 4]
    with pytest.raises(ValueError):
        h.move_book(db, b3, before=b3)
    with pytest.raises(KeyError):
        h.add_book(db, "x", after="nope")
    assert len(h._timeline(db)) == 4                          # 校验失败不会留下半成品


def test_story_time_follows_timeline_and_assignment(tmp_path):
    db = DB(tmp_path / "studio.db")
    db.x("INSERT INTO chapters(ch, current, story_day) VALUES (1, 1, 5)")
    db.x("INSERT INTO chapters(ch, current, story_day) VALUES (2, 1, 9)")
    pre = h.add_book(db, "前传", before="b1")
    v = h.add_volume(db, pre)
    assert v == f"{pre}v2"
    h.assign_chapters(db, f"{pre}v1", [2])                    # 第 2 章划进前传
    assert h.book_of_chapter(db, 2) == pre and h.book_of_chapter(db, 1) == "b1"
    st = {r["ch"]: r["story_time"] for r in db.q("SELECT ch, story_time FROM chapters")}
    assert st[2] < st[1]                                      # 前传的章节在故事时间上早于本篇
    h.move_book(db, pre, after="b1")
    st = {r["ch"]: r["story_time"] for r in db.q("SELECT ch, story_time FROM chapters")}
    assert st[2] > st[1]                                      # 移动时间轴后派生值自动重算


def test_invalid_mode_rejected(tmp_path):
    db = DB(tmp_path / "studio.db")
    with pytest.raises(ValueError):
        h.add_book(db, "x", continuity_mode="whatever")
    with pytest.raises(ValueError):
        h.set_continuity(db, "b1", "whatever")
    h.set_continuity(db, "b1", "episodic")
    assert db.one("SELECT continuity_mode FROM books")["continuity_mode"] == "episodic"
