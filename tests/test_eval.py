"""评测：植入不污染定稿和 canon；分层抽样；三个系统；打分与 Wilson 区间。"""
import asyncio

from helpers import Answers, seeded, write_chapter
from eval.plant import choose, clone, make_plants
from eval.score import bucket, score, wilson
from eval.systems import ChunkRAG, Detection, FullContext, Ours
from novelstudio.machine import Studio
from novelstudio.kernel.llm import FakeLLM

INJ = {"deltas": [{"entity": "c_linhan", "slot": "伤势", "key": "右手", "op": "set", "value": "骨裂",
                   "quote": "林寒右手骨裂"}]}
LIFT = "他右手一抄，拎起三百斤的石锁。"
HEAL = "服下回春丹后，林寒右手的骨裂痊愈了，他提起石锁毫不费力。"


def book(tmp_path, answers):
    s = seeded(tmp_path, answers=answers, n_chapters=4)
    write_chapter(s, 1, [("s1", "林寒右手骨裂，疼得冷汗直流。")], raw=INJ)
    for ch in (2, 3, 4):
        write_chapter(s, ch, [("s1", f"第{ch}天，林寒在青云宗练剑。"), ("s1", "苏瑶在一旁看着。")])
    return s


def test_plants_are_side_versions_and_canon_untouched(tmp_path):
    answers = Answers(plant=[{"sentence": LIFT}], distract=[{"sentence": HEAL}])
    s = book(tmp_path / "book", answers)
    clone(tmp_path / "book", tmp_path / "work")
    w = Studio(tmp_path / "work", FakeLLM(completions=answers), n_chapters=4)
    picks = choose(w, 2, seed=1, distractor_ratio=0.5)
    assert {k for _, _, k in picks} == {"violation", "distractor"}
    assert all(f["entity"] == "c_linhan" and f["slot"] in ("伤势", "境界") for f, _, _ in picks)
    plants = asyncio.run(make_plants(w, picks))
    for p in plants:
        assert w.chapters.current(p.tgt_ch) != p.version                         # 植入版本不是定稿
        assert p.sentence in w.chapters.text(p.version)
        assert p.sentence not in w.chapters.text(w.chapters.current(p.tgt_ch))
        assert p.src_ch == 1 and p.distance == p.tgt_ch - 1
    assert s.db.one("SELECT COUNT(*) AS n FROM versions")["n"] == 4               # 原书没有被碰


def test_systems_and_scoring(tmp_path):
    def scan(m):
        user = m[1]["content"]
        if "拎起三百斤的石锁" in user:
            fid = int(next(l for l in user.splitlines() if "伤势" in l)[1:].split(" ")[0])
            return {"violations": [{"fact_id": fid, "quote": "拎起三百斤的石锁", "why": "x"}]}
        return {"violations": []}
    answers = Answers(plant=[{"sentence": LIFT}], constraint_scan=[scan] * 5,
                      fullctx=[{"contradictions": [{"quote": "拎起三百斤的石锁", "src_ch": 2, "why": "x"}]}],
                      rag=[{"contradictions": []}])
    s = book(tmp_path, answers)
    [p] = asyncio.run(make_plants(s, [(s.canon.state_after(3, "c_linhan", "伤势")[0], 4, "violation")]))
    ours = asyncio.run(Ours().detect(s, p))
    full = asyncio.run(FullContext().detect(s, p))
    rag = asyncio.run(ChunkRAG(k=1).detect(s, p))
    r_ours, r_full, r_rag = (score([p], {p.id: d}) for d in (ours, full, rag))
    assert r_ours["recall_all"]["hit"] == 1 and r_ours["evidence_acc"]["ok"] == 1
    assert r_full["recall_all"]["hit"] == 1 and r_full["evidence_acc"]["ok"] == 0   # 命中但引错了出处
    assert r_rag["recall_all"]["hit"] == 0
    assert "第1章" in answers.calls["fullctx"][0][1]["content"]
    rag_prompt = answers.calls["rag"][0][1]["content"]
    assert rag_prompt.count("[第") <= 2 * 2                    # 每个目标段落最多取 k=1 块


def test_full_context_truncates_oldest_first(tmp_path):
    s = book(tmp_path, Answers())
    bg = FullContext(budget_chars=60).background(s, 5)
    assert "第4章" in bg and "第1章" not in bg


def test_score_buckets_distractors_and_wilson():
    from eval.plant import Plant
    ps = [Plant("a", "violation", 1, "伤势", 1, 3, "x", LIFT, 9), Plant("b", "violation", 1, "伤势", 1, 30, "x", LIFT, 9),
          Plant("c", "distractor", 1, "伤势", 1, 4, "x", HEAL, 9)]
    dets = {"a": [Detection("拎起三百斤的石锁", 1)], "b": [Detection("完全无关的一句话", 1)],
            "c": [Detection("提起石锁毫不费力", 1)]}
    r = score(ps, dets)
    assert r["recall"]["≤5"]["hit"] == 1 and r["recall"][">20"]["hit"] == 0
    assert r["distractor_fp"]["fp"] == 1 and r["other_flags_per_sample"] == 1 / 3
    assert bucket(6) == "6–20" and wilson(0, 0) == (0.0, 0.0)
    lo, hi = wilson(3, 10)
    assert 0.1 < lo < 0.3 < hi < 0.7