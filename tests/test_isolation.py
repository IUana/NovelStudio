"""P8：跨部隔离的护栏测试（D43）。

做法：搭一个四部的小世界，每部的配角名、事实值、备注、摘要、线索都带唯一记号；然后在每个视角下跑一遍真实流水线
（细纲 → 写稿 → 检测 → 抽取，加上只读工具和 Router），把模型收到的**每一条消息**都录下来，断言不该看到的记号
一个都没出现。只测「模型看到了什么」，不测实现细节：以后加了新的上下文来源，只要漏了，这里就会红。
每个视角还带正向对照（该看到的记号确实出现），防止测试因为什么都没录到而空过。

时间线：前传 pre(第5章) → 第一部 b1(第1、2章) → 第二部 b2(第3、4章) → 外传 ep(第6章，episodic)。写作顺序就是章号。
"""
import asyncio
import json
import re

import pytest

from helpers import PLAN, Answers, Script, seeded
from novelstudio import hierarchy as h
from novelstudio.detect import detect
from novelstudio.router import Router

B1 = ["阿青", "【一部配角口吻】", "【一部伤】", "【一部备注】", "【一部配角备注】", "【一部摘要】", "【一部终章摘要】", "【一部线索】", "t_b1"]
B2 = ["黑袍人甲", "【二部境界】", "【二部配角目标】", "【二部备注】", "【二部摘要】", "【二部线索】", "【二部跨部线索】", "t_b2"]
CH4 = ["【四章伤】", "【四章备注】", "【四章摘要】", "【四章原文】"]
PRE = ["老药师", "【前传目标】", "【前传备注】", "【前传摘要】", "【前传原文】"]
EP = ["小狐", "【外传备注】", "【外传摘要】", "【外传原文】"]
PROBE = "阿青 黑袍人甲 老药师 小狐 【一部 【二部 【四章 【前传 【外传"

PLAN7 = {**PLAN, "story_day": 99}   # 第 7 章在每部里都排在已写各章之后
# 校验失败的报错会列「可选人物 / 可选线索」给模型看：这两份细纲故意不合格，让报错路径也被录进去
BAD_CHAR = {**PLAN7, "scenes": [{**PLAN["scenes"][0], "characters": ["c_linhan", "无名氏"]}]}
BAD_THREAD = {**PLAN7, "beats": [{**PLAN["beats"][0], "threads": [{"thread": "t_nope", "kind": "plant"}]}]}
DRAFT = {"paragraphs": [{"scene": "s1", "text": "林寒在青云宗后山独自练剑。"}]}
# 第 1 章的正文和摘要里点了阿青的名：前作的原文、摘要按视图可以继承，但没引入的配角名必须被抹成「某人」（D43）


class Recorder:
    """包一层剧本：模型每次被调用时，把它收到的全部消息（含工具结果）序列化存下来。"""

    def __init__(self, inner):
        self.inner, self.seen = inner, []

    def __call__(self, messages):
        # 分层摘要的生成调用不录：它浓缩的就是那一部自己（第一部的摘要当然可以提第一部的配角），
        # 产出（echo 后原样带着记号）存进 snapshots，再进别部上下文时才需要过视图——那一步照录照查
        if "[task:layer_summary]" in messages[0]["content"]:
            return self.inner(messages)
        # 只录模型「收到」的：system / user / 工具结果。assistant 消息是模型自己说的（比如它拿去查的名字）
        self.seen.append(json.dumps([m for m in messages if m["role"] != "assistant"], ensure_ascii=False))
        return self.inner(messages)

    def __getattr__(self, k):
        return getattr(self.inner, k)


def echo(messages):
    """分层摘要直接回显下层原文：上层摘要里漏了谁，记号就原样漏出来。"""
    return {"summary": messages[-1]["content"]}


def probe_tools(ch):
    """模型主动去查别部、未来的东西：工具结果也是模型可见内容。"""
    def tc(i, fn, **args):   # helpers.call 的第二个形参叫 name，和 lookup_entity 的 name 参数撞了
        return {"id": i, "type": "function", "function": {"name": fn, "arguments": json.dumps(args, ensure_ascii=False)}}
    return {"tool_calls": [tc("q1", "lookup_entity", name="阿青", ch=ch - 1),
                           tc("q2", "lookup_entity", name="黑袍人甲", ch=ch - 1),
                           tc("q3", "lookup_entity", name="老药师", ch=ch - 1),
                           tc("q4", "lookup_entity", name="林寒", ch=ch - 1),
                           tc("q5", "search_canon", query=PROBE, ch=ch - 1)]}


def put(s, ch, vol, text, *, deltas=(), notes=(), summary=""):
    h.set_active_volume(s.db, vol)
    s._save_plan("ch_plan", ch, PLAN, approved=1)
    vid = s.chapters.create(ch, [{"scene": "s1", "text": t} for t in text], PLAN["scenes"])
    s.chapters.set_current(ch, vid, final=True)
    for ent, slot, value, *key in deltas:
        s.canon.add_delta(ch, ent, slot, "set", value, key[0] if key else "", version=vid, quote=text[0][:6],
                          pid=s.chapters.paragraphs(vid)[0]["pid"])
    for ent, t in notes:
        s.db.x("INSERT INTO notes(ch, version, entity, text, quote) VALUES (?,?,?,?,?)", ch, vid, ent, t, text[0][:6])
    s.db.x("UPDATE chapters SET summary = ?, story_day = ? WHERE ch = ?", summary, ch, ch)
    return vid


def world(tmp_path, *, architect=(), writer=(), answers=None):
    script = Recorder(Script(architect_ch_plan=list(architect), writer_draft=list(writer)))
    comp = Recorder(answers or Answers(layer_summary=[echo] * 8))
    s = seeded(tmp_path, script, comp, n_chapters=2, target_chars=20)
    c = s.canon
    b2 = h.add_book(s.db, "第二部")
    pre = h.add_book(s.db, "前传", before="b1")
    ep = h.add_book(s.db, "外传", continuity_mode="episodic")
    for eid, name, owner in (("c_aqing", "阿青", "b1"), ("c_heipao", "黑袍人甲", b2), ("c_yaoshi", "老药师", pre),
                             ("c_xiaohu", "小狐", ep)):
        c.add_entity(eid, "character", name, tier="minor", scope="book", owner_id=owner)
    put(s, 1, "b1v1", ["林寒在山门练剑，阿青递来一壶茶。"], summary="【一部摘要】阿青送茶",
        deltas=[("c_linhan", "伤势", "【一部伤】", "左臂"), ("c_aqing", "位置", "l_qingyun")],
        notes=[("c_linhan", "【一部备注】"), ("c_aqing", "【一部配角备注】")])
    put(s, 2, "b1v1", ["林寒下山远行。"], summary="【一部终章摘要】阿青送别")
    put(s, 3, f"{b2}v1", ["林寒在京城结丹，有人在暗处窥伺。"], summary="【二部摘要】",
        deltas=[("c_linhan", "境界", "金丹【二部境界】"), ("c_heipao", "目标", "【二部配角目标】")],
        notes=[("c_linhan", "【二部备注】")])
    put(s, 4, f"{b2}v1", ["林寒右腿中了一箭【四章原文】。"], summary="【四章摘要】",
        deltas=[("c_linhan", "伤势", "【四章伤】", "右腿")], notes=[("c_linhan", "【四章备注】")])
    put(s, 5, f"{pre}v1", ["少年林寒随师父进山采药【前传原文】。"], summary="【前传摘要】",
        deltas=[("c_linhan", "目标", "【前传目标】"), ("c_yaoshi", "位置", "l_heishan")],
        notes=[("c_linhan", "【前传备注】")])
    put(s, 6, f"{ep}v1", ["林寒偶遇一只灵狐【外传原文】。"], summary="【外传摘要】", notes=[("c_linhan", "【外传备注】")])
    # 口吻卡是全系列共用的；PLAN 里在场的林寒、苏瑶都没卡，Writer 的文风段会走「前三张兜底」这条路
    s._save_plan("style", 0, {"metrics": {}, "character_voices": [
        {"entity": "c_aqing", "voice": "【一部配角口吻】"}, {"entity": "c_yaoshi", "voice": "倚老卖老"}]}, approved=1)
    c.add_thread("t_b1", "【一部线索】", 1, 2)
    c.add_thread("t_b2", "【二部线索】", 3, 4)
    c.add_thread("t_series2", "【二部跨部线索】", 3, None, scope="series")
    c.replay()
    return s, script, comp, {"b1": "b1", "b2": b2, "pre": pre, "ep": ep}


def seen(script, comp, extra=()):
    return script.seen + comp.seen + list(extra)


def leaks(texts, markers):
    # 工具报错会回显模型自己查的名字（「没有叫「阿青」的实体」），那不是泄漏
    texts = [re.sub(r"没有叫「[^」]*」", "", t) for t in texts]
    return sorted({m for m in markers if any(m in t for t in texts)})


def write_new_chapter(s, ch):
    """从细纲一路跑到回灌之后：细纲（含工具）→ 写稿（含工具）→ 检测 → 抽取。"""
    s._set("CH_PLAN", ch=ch, round=0, version=None)
    for _ in range(20):
        if asyncio.run(s.step()) == "NEXT":
            return
    raise AssertionError(f"没跑到 NEXT：{s.machine()['state']}")


def direct_tools(s, ch, ids):
    """Editor / Writer patch 才有的两个工具：按编号查事实、按 pid 读段落。编号和 pid 都是可猜的。"""
    s.work_ch = ch
    tb = s.toolbox
    out = []
    for fid in ids:
        try:
            out.append(tb["get_fact"].run(fact_id=fid))
        except Exception as e:   # ToolError 的文本也会给模型看
            out.append(str(e))
    for other in range(1, 7):
        try:
            out.append(tb["read_paragraph"].run(pid=f"p{other:03d}-001"))
        except Exception as e:
            out.append(str(e))
    s.work_ch = None
    return out


def all_delta_ids(s):
    return [r["id"] for r in s.db.q("SELECT id FROM deltas")]


@pytest.mark.parametrize("book", ["pre", "b2", "ep"])
def test_new_chapter_sees_only_its_world(tmp_path, book):
    s, script, comp, bid = world(tmp_path, architect=[probe_tools(7), BAD_CHAR, BAD_THREAD, PLAN7],
                                 writer=[probe_tools(7), DRAFT])
    h.set_active_volume(s.db, f"{bid[book]}v1")
    write_new_chapter(s, 7)
    texts = seen(script, comp, direct_tools(s, 7, all_delta_ids(s)))
    forbidden, required = {
        # 前传：时间线上最早，别的部全是「未来」
        "pre": (B1 + B2 + CH4 + EP, ["【前传摘要】", "【前传目标】", "老药师"]),
        # 第二部续写：前作的摘要和主角状态可以继承；前作配角（没引入）、更晚的外传、前作的 book 级线索不行
        "b2": (["阿青", "【一部配角口吻】", "【一部配角备注】", "【一部线索】", "t_b1", "老药师"] + EP,
               ["【二部境界】", "【四章伤】", "【一部终章摘要】", "【一部摘要】", "【前传摘要】", "【二部跨部线索】",
                "【四章原文】", "【前传原文】"]),
        # 外传（episodic）：只有 core 主角的槽位事实跨部延续（D39），别部的摘要、备注、配角、book 级线索都不继承
        "ep": (["阿青", "【一部配角口吻】", "【一部备注】", "【一部配角备注】", "【一部摘要】", "【一部终章摘要】", "【一部线索】", "t_b1",
                "黑袍人甲", "【二部配角目标】", "【二部备注】", "【二部摘要】", "【二部线索】", "t_b2", "【四章备注】", "【四章摘要】",
                "【四章原文】", "老药师", "【前传备注】", "【前传摘要】", "【前传原文】"],
               ["【二部境界】", "【四章伤】", "【前传目标】", "【外传摘要】", "【外传原文】", "小狐"]),
    }[book]
    assert leaks(texts, forbidden) == []
    assert leaks(texts, required) == sorted(required)        # 正向对照：录到了，而且该看的都看得到
    # 细纲的「故事天数不能倒退」按视图里的上一章算，不按 ch - 1（第 6 章是外传，和前传、第二部都不连着）
    assert script.tasks["architect_ch_plan"][0]["min_story_day"] == {"pre": 5, "b2": 4, "ep": 6}[book]


def test_book_opening_does_not_paste_previous_books_ending(tmp_path):
    """新一部的第一章不贴前一部结尾的原文（原文会带出没引入的配角），衔接靠部摘要；部内照常贴上一章结尾。"""
    from novelstudio.context import build_pack
    s, *_ = world(tmp_path)
    b2_open, b2_next, b1_open = build_pack(s, 3).text, build_pack(s, 4).text, build_pack(s, 1).text
    assert "林寒下山远行" not in b2_open and "【一部终章摘要】" in b2_open
    assert "林寒在京城结丹" in b2_next
    assert "【前传原文】" not in b1_open          # 前传在时间线上紧挨第一部，也一样


def test_scrub_replaces_hidden_names_only(tmp_path):
    s, *_ = world(tmp_path)
    assert s.canon_for(3).scrub("阿青给林寒送茶，小狐在黑山") == "某人给林寒送茶，某人在黑山"
    assert s.canon_for(1).scrub("阿青给林寒送茶") == "阿青给林寒送茶"     # 自己那部的配角照常
    assert s.canon.scrub("阿青") == "阿青"                                # 作者视角不抹
    s.canon.add_entity("c_lin", "character", "林", tier="minor", scope="book", owner_id="b1")
    assert s.canon_for(3).scrub("林寒") == "林寒"                         # 视图内名字里的短名不动


def test_recheck_earlier_chapter_does_not_see_later_chapters(tmp_path):
    """第二部写到第 4 章后回头改第 3 章（影响扫描、手改都会这样）：检测第 3 章不能用到第 4 章的东西。"""
    s, script, comp, _ = world(tmp_path)
    vid = s.chapters.patch(s.chapters.current(3), {s.chapters.paragraphs(s.chapters.current(3))[0]["pid"]:
                                                   "林寒在京城结丹，右腿完好如初。"})
    asyncio.run(detect(s, 3, vid))
    texts = seen(script, comp, direct_tools(s, 3, all_delta_ids(s)))
    assert leaks(texts, CH4 + EP) == []
    assert leaks(texts, ["【一部伤】", "【前传目标】"]) == ["【一部伤】", "【前传目标】"]


def test_router_answers_through_the_chapters_view(tmp_path):
    answers = Answers(router=[{"intent": "query", "slots": {"entity": "林寒", "ch": 5}},
                              {"intent": "query", "slots": {"entity": "林寒", "ch": 3}},
                              {"intent": "query", "slots": {"entity": "阿青", "ch": 3}},
                              {"intent": "query", "slots": {"entity": "阿青", "ch": 1}}],
                      layer_summary=[echo] * 4)
    s, *_ = world(tmp_path, answers=answers)
    r = Router(s)
    pre_end = asyncio.run(r.handle("前传结尾时林寒怎么样"))["text"]
    assert leaks([pre_end], B1 + B2 + CH4 + EP) == [] and "【前传目标】" in pre_end
    b2_open = asyncio.run(r.handle("第二部第一章结束时林寒怎么样"))["text"]
    assert leaks([b2_open], CH4 + EP) == [] and "【二部境界】" in b2_open and "【一部伤】" in b2_open
    assert "没有记录" in asyncio.run(r.handle("第二部里阿青在哪"))["text"]      # 没被引入的前作配角
    assert "青云宗" in asyncio.run(r.handle("第一部里阿青在哪"))["text"]            # 在自己那部里照常回答


def test_cast_import_is_the_only_way_back(tmp_path):
    """引入名单是前作配角回到后面的部的唯一通道（D37）：引入前看不到，引入后带着最近状态出现。"""
    s, script, comp, bid = world(tmp_path, architect=[probe_tools(7), PLAN7], writer=[DRAFT])
    h.add_cast(s.db, bid["b2"], ["c_aqing"])
    h.set_active_volume(s.db, f"{bid['b2']}v1")
    write_new_chapter(s, 7)
    texts = seen(script, comp)
    back = ["阿青", "【一部配角备注】", "【一部配角口吻】"]
    assert leaks(texts, back) == sorted(back)
    assert leaks(texts, ["小狐", "老药师", "黑袍人甲"]) == ["黑袍人甲"]          # 本部配角可见，其他照旧
