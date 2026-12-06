"""检测流水线：规则、约束扫描的证据校验、动机/细纲、文风 lint、误报裁决后的抑制。"""
import asyncio
import json

from helpers import PLAN, Answers, seeded, write_chapter
from novelstudio.detect import detect

INJURY = [("s1", "林寒右手骨裂，疼得冷汗直流。")]
INJURY_RAW = {"deltas": [{"entity": "c_linhan", "slot": "伤势", "key": "右手", "op": "set", "value": "骨裂",
                          "days": 30, "quote": "林寒右手骨裂"}]}
DRAFT = [("s1", "清晨，林寒来到演武场。"), ("s1", "他右手一抄，拎起三百斤的石锁，苏瑶看呆了。")]


def draft(s, ch, texts=DRAFT, plan=PLAN):
    return write_chapter(s, ch, texts, plan=plan, final=False)


def test_constraint_scan_keeps_real_evidence_and_drops_fabricated(tmp_path):
    ans = Answers(constraint_scan=[lambda m: {"violations": [
        {"fact_id": fid[0], "quote": "他右手一抄，拎起三百斤的石锁", "why": "右手骨裂未愈", "severity": "high"},
        {"fact_id": fid[0], "quote": "他用右手挥剑斩断了木桩", "why": "编出来的引句"},
        {"fact_id": 99999, "quote": "拎起三百斤的石锁", "why": "编出来的事实编号"}]}])
    s = seeded(tmp_path, answers=ans)
    write_chapter(s, 1, INJURY, raw=INJURY_RAW)
    fid = [s.canon.state_after(1, "c_linhan", "伤势")[0]["id"]]
    v = draft(s, 2)
    cands = asyncio.run(detect(s, 2, v))
    assert len(cands) == 1
    c = cands[0]
    assert c.kind == "continuity" and c.fact_ids == fid and c.pids == [s.chapters.paragraphs(v)[1]["pid"]]
    prompt = ans.calls["constraint_scan"][0][1]["content"]
    assert f"#{fid[0]} 林寒 · 伤势[右手] = 骨裂" in prompt and "[p002-" in prompt   # 编号事实 + 带 pid 的草稿
    rejected = [json.loads(r["data"])["why"] for r in s.db.q("SELECT data FROM log WHERE kind = 'evidence_rejected'")]
    assert sorted(rejected) == ["fact_id", "quote"]


def test_rules_dead_teleport_and_realm(tmp_path):
    # 草稿的抽取结果（规则检测要用）；第 1 章定稿的抽取由 write_chapter 直接给出
    ans = Answers(extract=[{"deltas": [{"entity": "c_linhan", "slot": "境界", "op": "set", "value": "练气一层",
                                        "quote": "林寒的修为跌回了练气一层"}]}])
    s = seeded(tmp_path, answers=ans)
    write_chapter(s, 1, [("s1", "玄机子死在了林寒怀里。"), ("s1", "林寒悲愤之下，一举突破筑基。")], raw={"deltas": [
        {"entity": "c_master", "slot": "生死", "op": "set", "value": "死亡", "quote": "玄机子死在了林寒怀里"},
        {"entity": "c_linhan", "slot": "境界", "op": "set", "value": "筑基初期", "quote": "一举突破筑基"}]})
    plan = {"story_day": 20, "scenes": [{"id": "s1", "location": "l_heishan", "characters": ["c_linhan", "c_master"]}],
            "beats": [{"id": "b1", "scene": "s1", "text": "师徒在黑山练剑"}]}
    v = draft(s, 2, [("s1", "黑山之巅，师父负手而立，看林寒练剑。"), ("s1", "林寒的修为跌回了练气一层。")], plan)
    cands = asyncio.run(detect(s, 2, v))
    by = {}
    for c in cands:
        by.setdefault(c.source, []).append(c)
    assert set(by) >= {"rule:dead", "rule:teleport", "rule:realm"}
    assert by["rule:dead"][0].severity == "high" and "师父" in by["rule:dead"][0].quote
    assert any("林寒" in c.message and "黑山" in c.message for c in by["rule:teleport"])
    assert "筑基初期" in by["rule:realm"][0].message


def test_editorial_missing_beat_and_style_lint(tmp_path):
    plan = {**PLAN, "beats": [{"id": "b1", "scene": "s1", "text": "林寒受伤"}, {"id": "b2", "scene": "s1",
                                                                               "text": "苏瑶送来残玉"}]}
    ans = Answers(editorial=[{"motivation": [{"quote": "并不存在的一句话啊啊", "fact_ids": [], "why": "x"}],
                              "beats": [{"beat": "b1", "covered": True}, {"beat": "b2", "covered": False},
                                        {"beat": "b9", "covered": False}]}])
    s = seeded(tmp_path, answers=ans)
    v = draft(s, 1, [("s1", "林寒不禁一愣，仿佛看见了什么。"), ("s1", "林寒不禁皱眉，仿佛想起往事。"),
                     ("s1", "林寒不禁叹气，仿佛老了十岁。")], plan)
    cands = asyncio.run(detect(s, 1, v))
    kinds = sorted((c.kind, c.blocking) for c in cands)
    assert ("beat", True) in kinds and ("motivation", True) not in kinds        # 引句对不上的动机问题被丢弃
    assert [c.beat for c in cands if c.kind == "beat"] == ["b2"]                # 细纲里没有的 b9 被忽略
    styles = [c for c in cands if c.kind == "style"]
    assert styles and not any(c.blocking for c in styles)


def test_detector_error_ruling_suppresses_fact_in_same_chapter(tmp_path):
    def hit(m):  # 找到「伤势」那条事实的编号，报它被违反
        line = next(l for l in m[1]["content"].splitlines() if "伤势" in l)
        return {"violations": [{"fact_id": int(line[1:].split(" ")[0]), "quote": "拎起三百斤的石锁", "why": "x"}]}
    ans = Answers(constraint_scan=[hit])
    s = seeded(tmp_path, answers=ans)
    write_chapter(s, 1, INJURY, raw=INJURY_RAW)
    v = draft(s, 2)
    cands = asyncio.run(detect(s, 2, v))
    assert len(cands) == 1
    s.db.x("INSERT INTO issues(ch, version, kind, action, fact_ids, status) VALUES (2, ?, 'continuity', 'patch', ?, 'open')",
           v, json.dumps(cands[0].fact_ids))
    s.rule(s.db.one("SELECT id FROM issues")["id"], "detector_error")
    assert asyncio.run(detect(s, 2, v)) == []
    assert "伤势" not in ans.calls["constraint_scan"][1][1]["content"]   # 被裁定为误报的事实不再交给模型