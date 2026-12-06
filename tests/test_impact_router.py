"""改设定的影响分析与单向扫描修复；Router 的查询、提议、确认、反问与暂停。"""
import asyncio

from helpers import Answers, Script, seeded, write_chapter
from novelstudio.router import Router

CH1 = [("s1", "林寒右手骨裂，疼得冷汗直流。")]
CH2 = [("s1", "林寒的右手还缠着绷带，隐隐作痛。")]
CH3 = [("s1", "苏瑶在药圃里采药。")]
RIGHT = {"deltas": [{"entity": "c_linhan", "slot": "伤势", "key": "右手", "op": "set", "value": "骨裂",
                     "quote": "林寒右手骨裂"}]}


def book(tmp_path, script=None, answers=None):
    s = seeded(tmp_path, script, answers, n_chapters=3, target_chars=30)
    write_chapter(s, 1, CH1, raw=RIGHT)
    write_chapter(s, 2, CH2)
    write_chapter(s, 3, CH3)
    s._set("DONE", ch=3)
    return s


def scan_by_text(m):
    """假审校：章节里还写着「右手」、而事实已经是「左手」时，报矛盾。"""
    user = m[1]["content"]
    left = next((l for l in user.splitlines() if "伤势[左手]" in l), None)
    draft = user.split("草稿")[-1]
    if left and "右手" in draft:
        quote = next(seg for seg in ("林寒右手骨裂", "林寒的右手还缠着绷带") if seg in draft)
        return {"violations": [{"fact_id": int(left[1:].split(" ")[0]), "quote": quote, "why": "设定已改为左手"}]}
    return {"violations": []}


def to_left(task, messages):
    return {"patches": [{"pid": pid, "text": text.replace("右手", "左手")} for pid, text in task["targets"].items()]}


def extract_by_text(m):
    text = m[1]["content"].split("## 正文")[-1]
    if "左手骨裂" in text:
        return {"deltas": [{"entity": "c_linhan", "slot": "伤势", "key": "左手", "op": "set", "value": "骨裂",
                            "quote": "林寒左手骨裂"}], "summary": "改写后"}
    return {"deltas": [], "summary": "改写后"}


def test_change_setting_scan_then_forward_sweep(tmp_path):
    answers = Answers(constraint_scan=[scan_by_text] * 20, extract=[extract_by_text] * 10,
                      router=[{"intent": "change_setting", "slots": {"entity": "林寒", "slot": "伤势", "ch": 1,
                                                                      "old_key": "右手", "key": "左手"}}])
    script = Script(writer_patch=[to_left, to_left])
    s = book(tmp_path, script, answers)
    r = Router(s)
    prop = asyncio.run(r.handle("第一章受伤的其实是左手"))
    assert prop["type"] == "proposal" and "将作废" in prop["preview"] and "伤势[左手]" in prop["preview"]
    assert asyncio.run(s.run_tasks()) == 0                    # 没确认就不执行
    r.confirm(prop["task_id"])
    asyncio.run(s.run_tasks())
    import json
    report = json.loads(s.db.one("SELECT result FROM tasks WHERE id = ?", prop["task_id"])["result"])
    assert [c["ch"] for c in report["chapters"]] == [1, 2]   # 第 1 章本身和第 2 章受影响，第 3 章不受影响
    r.queue_sweep(report["from_ch"], {1: "auto", 2: "auto"})
    asyncio.run(s.run_tasks())
    assert "左手" in s.chapters.text(s.chapters.current(1)) and "左手" in s.chapters.text(s.chapters.current(2))
    assert s.chapters.version(s.chapters.current(3))["parent"] is None          # 第 3 章没动
    keys = {f["key"] for f in s.canon.state_after(3, "c_linhan", "伤势")}
    assert keys == {"左手"}                                   # 重抽 + 重放后 canon 里不再有右手


def test_query_answers_from_canon_with_evidence(tmp_path):
    answers = Answers(router=[{"intent": "query", "slots": {"entity": "林师兄", "slot": "伤势"}},
                              {"intent": "query", "slots": {"entity": "张三"}}])
    s = book(tmp_path, answers=answers)
    r = Router(s)
    a = asyncio.run(r.handle("林寒的伤怎么样了"))
    assert a["type"] == "answer" and "骨裂" in a["text"] and "林寒右手骨裂" in a["text"]
    assert asyncio.run(r.handle("张三在哪"))["type"] == "clarify"
    assert s.db.one("SELECT COUNT(*) AS n FROM log WHERE kind = 'router'")["n"] == 2


def test_rewrite_unfinished_and_clarify_and_pause(tmp_path):
    answers = Answers(router=[{"intent": "rewrite", "slots": {"ch": 9, "instruction": "更紧张"}},
                              {"intent": "clarify", "question": "你想改哪一章？"},
                              {"intent": "control", "slots": {"action": "pause"}},
                              {"intent": "adjust_outline", "slots": {"from_ch": 2, "instruction": "加一场比武"}}])
    s = book(tmp_path, answers=answers)
    r = Router(s)
    assert "还没定稿" in asyncio.run(r.handle("把第九章写得更紧张"))["question"]
    assert asyncio.run(r.handle("改一下"))["question"] == "你想改哪一章？"
    assert asyncio.run(r.handle("先停一下"))["type"] == "done"
    assert asyncio.run(s.run_until_blocked()) == "PAUSED"
    assert "已经写完了" in asyncio.run(r.handle("第二章起加一场比武"))["question"]



def test_router_switches_write_mode(tmp_path):
    answers = Answers(router=[{"intent": "control", "slots": {"action": "auto"}},
                              {"intent": "control", "slots": {"action": "gated"}}])
    s = book(tmp_path, answers=answers)
    r = Router(s)
    assert asyncio.run(r.handle("开启自动值守"))["type"] == "done"
    assert s.is_auto() is True
    assert asyncio.run(r.handle("我想自己来确认"))["type"] == "done"
    assert s.is_auto() is False
    assert s.db.one("SELECT COUNT(*) AS n FROM log WHERE kind = 'mode_switch'")["n"] == 2
    assert not s.db.get("paused")
