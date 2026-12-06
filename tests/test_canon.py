"""canon 与章节版本：重放、半开区间、版本切换、作废、伏笔状态、段落 patch / diff / 定位。"""
from helpers import seeded, write_chapter

INJURY = "林寒右手骨裂，疼得冷汗直流。"


def injure(s):
    return write_chapter(s, 1, [("s1", "演武场上剑光一闪。"), ("s1", INJURY)], raw={"deltas": [
        {"entity": "c_linhan", "slot": "伤势", "key": "右手", "op": "set", "value": "骨裂", "days": 30,
         "quote": "林寒右手骨裂"}]})


def test_bible_seeds_state_at_chapter_zero(tmp_path):
    s = seeded(tmp_path)
    realm = s.canon.state_after(0, "c_linhan", "境界")
    assert [f["value"] for f in realm] == ["练气三层"]
    assert s.canon.realm_rank("练气三层") == 0 and s.canon.realm_rank("筑基初期") == 1


def test_half_open_interval_and_stable_fact_ids(tmp_path):
    s = seeded(tmp_path)
    injure(s)
    write_chapter(s, 2, [("s1", "林寒闭关养伤。")])
    write_chapter(s, 3, [("s1", "服下回春丹，林寒右手的骨裂终于痊愈。")], raw={"deltas": [
        {"entity": "c_linhan", "slot": "伤势", "key": "右手", "op": "end", "quote": "林寒右手的骨裂终于痊愈"}]})
    fact = s.canon.state_after(1, "c_linhan", "伤势")[0]
    assert s.canon.state_after(2, "c_linhan", "伤势")[0]["id"] == fact["id"]
    assert s.canon.state_after(3, "c_linhan", "伤势") == []       # 第 3 章结束时伤已经好了
    s.canon.replay()
    assert s.canon.fact(fact["id"])["to_ch"] == 3                # 重放后 id 不变，issue 引用不会失效


def test_only_current_final_version_counts(tmp_path):
    s = seeded(tmp_path)
    v1 = injure(s)
    v2 = s.chapters.patch(v1, {s.chapters.paragraphs(v1)[1]["pid"]: "林寒毫发无伤。"})
    assert s.canon.state_after(1, "c_linhan", "伤势")             # v2 还不是 current
    s.chapters.set_current(1, v2, final=True)
    s.canon.replay()
    assert s.canon.state_after(1, "c_linhan", "伤势") == []       # 换版本后旧版本的增量自动退出 canon
    s.chapters.set_current(1, v1, final=True)
    s.canon.replay()
    assert s.canon.state_after(1, "c_linhan", "伤势")             # 回滚 = 移指针 + 重放


def test_void_and_manual_override(tmp_path):
    s = seeded(tmp_path)
    injure(s)
    d = s.db.one("SELECT id FROM deltas WHERE slot = '伤势'")["id"]
    s.canon.void(d, "作者改设定")
    s.canon.add_delta(1, "c_linhan", "伤势", "set", "骨裂", "左手", source="manual")
    s.canon.replay()
    assert [f["key"] for f in s.canon.state_after(1, "c_linhan", "伤势")] == ["左手"]


def test_resolve_and_mentioned(tmp_path):
    s = seeded(tmp_path)
    assert s.canon.resolve("林师兄") == "c_linhan" and s.canon.resolve("c_suyao") == "c_suyao"
    assert s.canon.resolve("路人甲") is None
    assert set(s.canon.mentioned("师父看着苏瑶")) == {"c_master", "c_suyao"}


def test_thread_status_due_and_problems(tmp_path):
    s = seeded(tmp_path)
    assert [t["todo"] for t in s.canon.threads_due(1)] == ["plant"]
    write_chapter(s, 1, [("s1", "林寒在废墟里捡到一块残玉，玉上刻着古怪的纹路。")],
                  raw={"threads": [{"thread": "t_jade", "kind": "plant", "quote": "捡到一块残玉"}]})
    assert s.canon.thread_status(1)["t_jade"]["planted"] == 1
    assert [t["todo"] for t in s.canon.threads_due(2)] == ["approach"]
    write_chapter(s, 2, [("s1", "无事发生。")])
    write_chapter(s, 3, [("s1", "依旧无事。")])
    assert [p["problem"] for p in s.canon.thread_problems(3)] == ["overdue"]


def test_thread_first_advance_or_resolve_counts_as_planted(tmp_path):
    s = seeded(tmp_path)
    s.canon.add_thread("t_quick", "速决悬念", 2, 2)
    v1 = s.chapters.create(1, [{"scene": "s1", "text": "残玉在夜里微微发烫。"}])
    s.chapters.set_current(1, v1, final=True)
    s.db.x("INSERT INTO thread_events(thread, ch, version, kind, quote) VALUES ('t_jade', 1, ?, 'advance', '微微发烫')", v1)
    assert s.canon.thread_status(1)["t_jade"] == {
        "id": "t_jade", "title": "残玉的来历", "plant_ch": 1, "payoff_ch": 3,
        "planted": 1, "resolved": None, "advanced": [],
        "book_id": "b1", "scope": "book", "planned_payoff_book": None, "status": "open",
    }
    assert s.canon.thread_problems(1) == []
    v2 = s.chapters.create(2, [{"scene": "s1", "text": "残玉亮起，谜底当场揭晓。"}])
    s.chapters.set_current(2, v2, final=True)
    s.db.x("INSERT INTO thread_events(thread, ch, version, kind, quote) VALUES ('t_jade', 2, ?, 'plant', '残玉亮起')", v2)
    s.db.x("INSERT INTO thread_events(thread, ch, version, kind, quote) VALUES ('t_quick', 2, ?, 'resolve', '谜底当场揭晓')", v2)
    st = s.canon.thread_status(2)
    assert st["t_jade"]["planted"] == 1 and st["t_jade"]["advanced"] == [2]
    assert st["t_quick"]["planted"] == 2 and st["t_quick"]["resolved"] == 2
    assert s.canon.thread_problems(2) == []


def test_patch_keeps_pids_split_and_delete(tmp_path):
    s = seeded(tmp_path)
    v1 = s.chapters.create(1, [{"scene": "s1", "text": t} for t in ("甲段。", "乙段。", "丙段。")])
    a, b, c = [p["pid"] for p in s.chapters.paragraphs(v1)]
    v2 = s.chapters.patch(v1, {b: "乙段改写。\n\n新插入的一段。", c: ""})
    pids = [p["pid"] for p in s.chapters.paragraphs(v2)]
    assert pids[:2] == [a, b] and len(pids) == 3 and pids[2] not in (a, b, c)
    ops = {d["pid"]: d["op"] for d in s.chapters.diff(v1, v2)}
    assert ops[a] == "same" and ops[b] == "changed" and ops[c] == "removed" and ops[pids[2]] == "added"
    assert s.chapters.changed_pids(v1, v2) == {b, pids[2]}
    assert s.chapters.version(v2)["parent"] == v1 and s.chapters.text(v1).startswith("甲段")  # 旧版本不变


def test_locate_ignores_punctuation_and_rejects_short(tmp_path):
    s = seeded(tmp_path)
    v = s.chapters.create(1, [{"scene": "s1", "text": "他说：“走吧，去黑山。”"}])
    pid = s.chapters.paragraphs(v)[0]["pid"]
    assert s.chapters.locate(v, "他说「走吧 去黑山」") == pid
    assert s.chapters.locate(v, "黑山") is None              # 太短，不能当证据
    assert s.chapters.locate(v, "他说走吧去青云宗") is None