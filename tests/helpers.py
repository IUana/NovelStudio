"""测试夹具：按角色路由的假 stream()、按任务类型路由的假 complete()、一份固定的设定集。全部不联网。"""
import json
import re
from collections import defaultdict

from novelstudio import extract as ex
from novelstudio.architect import apply_bible
from novelstudio.kernel.llm import FakeLLM
from novelstudio.machine import Studio

SUBMIT = {"architect_bible": "submit_bible", "architect_outline": "submit_outline",
          "architect_ch_plan": "submit_ch_plan", "writer_draft": "submit_chapter", "writer_patch": "submit_patch",
          "editor": "submit_triage", "editor_repropose": "submit_plan"}

DEFAULTS = {
    "extract": {"deltas": [], "summary": "（摘要）"},
    "extract_batch": {"chapters": []},
    "constraint_scan": {"violations": []},
    "editorial": {"motivation": [], "beats": [], "voice_drift": []},
    "arc_summary": {"summary": "（十章卷宗浓缩摘要）"},
    "layer_summary": {"summary": "（分层前情提要）"},
    "style_distill": {"narrative_voice": "冷峻克制", "pacing_habit": "短句推进", "structural_craft": "冷悬念收尾",
                      "dialogue_archetypes": "惜字如金", "character_voices": [], "banned_words": []},
    "style_revise": {"override_pov": "", "narrative_voice": "冷峻克制", "pacing_habit": "短句推进",
                     "structural_craft": "", "dialogue_archetypes": "", "character_voices": [], "banned_words": []},
    "style_voices": {"character_voices": []},
    "onboard_route": {"targets": ["outline"]},
}


def call(id_, name, **args):
    return {"id": id_, "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}


class Script:
    """假 stream()：按 system prompt 第一行的 [role:xxx] 取剧本。

    剧本条目：
    - dict：submit 工具的参数
    - str：一句普通回复（不提交，用来测「没提交」）
    - {"tool_calls": [...]}：原样返回（用来测调用别的工具）
    - callable(task, messages)：按任务内容动态生成上面任意一种
    worker 收到「已提交并通过校验」后回一句「完成」；收到报错或其他工具结果时取下一条。"""

    def __init__(self, **roles):
        self.roles = {k: list(v) for k, v in roles.items()}
        self.tasks = defaultdict(list)
        self.n = 0

    def __call__(self, messages):
        role = re.match(r"\[role:(\w+)\]", messages[0]["content"]).group(1)
        last = messages[-1]
        if last["role"] == "tool" and last["content"].startswith("已提交并通过校验"):
            return "完成"
        task = json.loads(messages[1]["content"].removeprefix("<task>\n").removesuffix("\n</task>"))
        if last["role"] == "user":
            self.tasks[role].append(task)
        queue = self.roles.get(role)
        if not queue:
            raise AssertionError(f"{role} 的剧本用完了")
        item = queue.pop(0)
        item = item(task, messages) if callable(item) else item
        if isinstance(item, str) or "tool_calls" in item:
            return item
        self.n += 1
        return {"tool_calls": [call(f"t{self.n}", SUBMIT[role], **item)]}


class Answers:
    """假 complete()：按 system prompt 里的 [task:xxx] 取剧本，没有剧本就回默认值（不报问题）。"""

    def __init__(self, **tasks):
        self.queues = {k: list(v) for k, v in tasks.items()}
        self.calls = defaultdict(list)

    def __call__(self, messages):
        kind = re.search(r"\[task:(\w+)\]", messages[0]["content"]).group(1)
        self.calls[kind].append(messages)
        q = self.queues.get(kind)
        if q:
            item = q.pop(0)
        elif kind in DEFAULTS:
            item = DEFAULTS[kind]
        else:
            raise AssertionError(f"{kind} 没有剧本")
        item = item(messages) if callable(item) else item
        return item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)


BIBLE = {
    "title": "逐火", "premise": "被逐出宗门的少年追查灭门真相。",
    "realms": ["练气", "筑基", "金丹"],
    "entities": [
        {"id": "c_linhan", "kind": "character", "name": "林寒", "aliases": ["林师兄"]},
        {"id": "c_suyao", "kind": "character", "name": "苏瑶"},
        {"id": "c_master", "kind": "character", "name": "玄机子", "aliases": ["师父"]},
        {"id": "l_qingyun", "kind": "location", "name": "青云宗"},
        {"id": "l_heishan", "kind": "location", "name": "黑山"},
        {"id": "i_jade", "kind": "item", "name": "残玉"},
    ],
    "initial": [
        {"entity": "c_linhan", "slot": "境界", "value": "练气三层"},
        {"entity": "c_linhan", "slot": "位置", "value": "l_qingyun"},
        {"entity": "c_suyao", "slot": "位置", "value": "l_qingyun"},
        {"entity": "c_master", "slot": "位置", "value": "l_qingyun"},
        {"entity": "c_linhan", "slot": "目标", "value": "查清灭门真相"},
    ],
    "threads": [{"id": "t_jade", "title": "残玉的来历", "plant_ch": 1, "payoff_ch": 3}],
    "rules": [{"kind": "power", "key": "御剑", "value": "练气期不能御剑飞行"}],
}

PLAN = {"story_day": 1,
        "scenes": [{"id": "s1", "location": "l_qingyun", "characters": ["c_linhan", "c_suyao"]}],
        "beats": [{"id": "b1", "scene": "s1", "text": "林寒在演武场受伤", "threads": []}]}


def make_studio(tmp, script=None, answers=None, **kw) -> Studio:
    llm = FakeLLM(script=script or Script(), completions=answers or Answers())
    kw.setdefault("n_chapters", 3)
    kw.setdefault("target_chars", 60)
    return Studio(tmp, llm, **kw)


def seeded(tmp, script=None, answers=None, **kw) -> Studio:
    """已经过了设定集和粗纲审批的 studio。"""
    s = make_studio(tmp, script, answers, **kw)
    apply_bible(s, json.loads(json.dumps(BIBLE)))
    s._save_plan("bible", 0, BIBLE, approved=1)
    s._save_plan("outline", 0, {"chapters": [{"ch": i, "summary": f"第{i}章梗概"} for i in range(1, s.n + 1)]}, approved=1)
    return s


def write_chapter(s, ch, texts, *, raw=None, plan=None, final=True, scenes=None):
    """直接写一章定稿（绕过 Writer），并用给定的抽取结果入库。texts: [(scene, text)]。"""
    plan = plan or PLAN
    s._save_plan("ch_plan", ch, plan, approved=1)
    vid = s.chapters.create(ch, [{"scene": sc, "text": t} for sc, t in texts], scenes or plan["scenes"])
    if final:
        s.chapters.set_current(ch, vid, final=True)
        result = ex.validate(s, ch, vid, {"summary": f"第{ch}章摘要", "story_day": ch * 10, **(raw or {})})
        s.db.put(f"extraction:{vid}", result)
        ex.apply(s, ch, vid, result)
    return vid