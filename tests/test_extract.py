"""抽取校验：引句、实体 id、槽位、境界、地点；新实体与别名提议；缓存与幂等。"""
import asyncio

from helpers import Answers, seeded, write_chapter
from novelstudio import extract as ex

TEXT = ["林寒右手骨裂，被抬回了青云宗。", "一个叫赵四的杂役把药送了过来，林寒低声道谢。", "苏瑶喊他「寒哥」。"]


def chapter(s):
    return write_chapter(s, 1, [("s1", t) for t in TEXT], final=False)


def test_validate_accepts_and_rejects(tmp_path):
    s = seeded(tmp_path)
    v = chapter(s)
    raw = {"deltas": [
        {"entity": "c_linhan", "slot": "伤势", "key": "右手", "op": "set", "value": "骨裂", "quote": "林寒右手骨裂"},
        {"entity": "c_linhan", "slot": "伤势", "key": "左腿", "op": "set", "value": "骨折", "quote": "林寒左腿骨折了"},
        {"entity": "c_nobody", "slot": "位置", "op": "set", "value": "l_qingyun", "quote": "被抬回了青云宗"},
        {"entity": "c_linhan", "slot": "伤势", "op": "set", "value": "骨裂", "quote": "林寒右手骨裂"},
        {"entity": "c_linhan", "slot": "境界", "op": "set", "value": "元婴", "quote": "林寒右手骨裂"},
        {"entity": "c_linhan", "slot": "位置", "op": "set", "value": "青云宗", "quote": "被抬回了青云宗"},
        {"entity": "c_zhaosi", "slot": "位置", "op": "set", "value": "l_qingyun", "quote": "叫赵四的杂役把药送了过来"},
    ],
        "new_entities": [{"id": "c_zhaosi", "kind": "character", "name": "赵四"},
                         {"id": "c_ghost", "kind": "character", "name": "鬼影"}],
        "new_aliases": [{"entity": "c_linhan", "alias": "寒哥"}, {"entity": "c_linhan", "alias": "寒少"}]}
    out = ex.validate(s, 1, v, raw)
    assert [(d["entity"], d["key"]) for d in out["deltas"]] == [("c_linhan", "右手"), ("c_zhaosi", "")]
    assert out["deltas"][0]["pid"] == s.chapters.paragraphs(v)[0]["pid"]
    whys = [r["why"] for r in out["rejected"] if r["kind"] == "delta"]
    assert len(whys) == 5
    assert any("引句" in w for w in whys) and any("未登记" in w for w in whys) and any("key" in w for w in whys)
    assert any("境界表" in w for w in whys) and any("地点 id" in w for w in whys)
    assert [e["id"] for e in out["new_entities"]] == ["c_zhaosi"]   # 鬼影没在正文里出现
    assert [a["alias"] for a in out["new_aliases"]] == ["寒哥"]


def test_extract_is_cached_per_version_and_apply_idempotent(tmp_path):
    ans = Answers(extract=[{"deltas": [{"entity": "c_linhan", "slot": "伤势", "key": "右手", "op": "set",
                                         "value": "骨裂", "quote": "林寒右手骨裂"}],
                            "new_entities": [{"id": "c_zhaosi", "kind": "character", "name": "赵四"}],
                            "story_day": 3, "summary": "林寒受伤。"}])
    s = seeded(tmp_path, answers=ans)
    v = chapter(s)
    s.chapters.set_current(1, v, final=True)
    r1 = asyncio.run(ex.extract(s, 1, v))
    r2 = asyncio.run(ex.extract(s, 1, v))
    assert r1 == r2 and len(ans.calls["extract"]) == 1
    ex.apply(s, 1, v, r1)
    ex.apply(s, 1, v, r1)
    assert s.db.one("SELECT COUNT(*) AS n FROM deltas WHERE version = ?", v)["n"] == 1
    assert s.canon.entity("c_zhaosi")["status"] == "proposed" and s.canon.entity("c_zhaosi")["first_ch"] == 1
    row = s.db.one("SELECT story_day, summary FROM chapters WHERE ch = 1")
    assert (row["story_day"], row["summary"]) == (3, "林寒受伤。")
    prompt = ans.calls["extract"][0][1]["content"]
    assert "林寒右手骨裂" in prompt and "c_linhan" in prompt and "练气 < 筑基" in prompt


def test_story_day_never_goes_backwards(tmp_path):
    s = seeded(tmp_path)
    write_chapter(s, 1, [("s1", "第一天。")], raw={"story_day": 10})
    write_chapter(s, 2, [("s1", "又一天。")], raw={"story_day": 4})
    assert s.canon.story_day(2) == 10


def test_thread_prompt_status_and_kind_normalization(tmp_path):
    s = seeded(tmp_path)
    v1 = write_chapter(s, 1, [("s1", "林寒摸出怀里的残玉，玉面冰凉。")], final=False)
    assert "t_jade：残玉的来历〔未埋设" in ex._prompt(s, 1, v1)
    r1 = ex.validate(s, 1, v1, {"threads": [{"thread": "t_jade", "kind": "advance", "quote": "摸出怀里的残玉"}]})
    assert r1["threads"][0]["kind"] == "plant"
    s.chapters.set_current(1, v1, final=True)
    ex.apply(s, 1, v1, r1)

    v2 = write_chapter(s, 2, [("s1", "玄机子道破了残玉的来历与秘密。")], final=False)
    assert "t_jade：残玉的来历〔第1章已埋设" in ex._prompt(s, 2, v2)
    r2 = ex.validate(s, 2, v2, {"threads": [
        {"thread": "t_jade", "kind": "plant", "quote": "道破了残玉的来历"},
        {"thread": "t_jade", "kind": "resolve", "quote": "残玉的来历与秘密"},
    ]})
    assert [t["kind"] for t in r2["threads"]] == ["advance", "resolve"]
    s.chapters.set_current(2, v2, final=True)
    ex.apply(s, 2, v2, r2)

    v3 = write_chapter(s, 3, [("s1", "林寒收起残玉继续赶路。")], final=False)
    assert "t_jade" not in ex._prompt(s, 3, v3)
    r3 = ex.validate(s, 3, v3, {"threads": [{"thread": "t_jade", "kind": "advance", "quote": "收起残玉继续赶路"}]})
    assert r3["threads"] == [] and len(r3["rejected"]) == 1