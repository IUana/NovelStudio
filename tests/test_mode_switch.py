"""写作模式热切换：gate_mode 运行时生效；常规审批点随模式放行，AWAIT_HUMAN 在运行时 auto 下仍硬停。"""
import asyncio

from helpers import Answers, Script, make_studio


def mk(tmp_path, **kw):
    return make_studio(tmp_path, Script(), Answers(), n_chapters=2, target_chars=20, **kw)


def at(s, state):
    s._set(state, ch=1, round=0, version=None)


def test_default_follows_constructor(tmp_path):
    assert mk(tmp_path / "a").is_auto() is False
    assert mk(tmp_path / "b", auto_approve=True).is_auto() is True


def test_runtime_switch_releases_routine_gate(tmp_path):
    s = mk(tmp_path)
    at(s, "AWAIT_OUTLINE")
    s.db.put("gate_mode", "gated")
    assert s._can_leave(s.machine()) is False
    s.db.put("gate_mode", "auto")                 # 热切换，无需重建 Studio
    assert s._can_leave(s.machine()) is True
    s.db.put("gate_mode", "gated")
    assert s._can_leave(s.machine()) is False     # 切回来立即重新设卡


def test_await_human_hard_stops_under_runtime_auto(tmp_path):
    s = mk(tmp_path)
    at(s, "AWAIT_HUMAN")
    s.db.put("gate_mode", "auto")
    assert s._can_leave(s.machine()) is False
    assert asyncio.run(s.step()) == "AWAIT_HUMAN"


def test_batch_auto_still_accepts_human(tmp_path):
    s = mk(tmp_path, auto_approve=True)           # CLI --auto / 评测：行为不变
    at(s, "AWAIT_HUMAN")
    assert s._can_leave(s.machine()) is True
    s.db.put("gate_mode", "auto")                 # 用户显式选过模式后改为硬停
    assert s._can_leave(s.machine()) is False
