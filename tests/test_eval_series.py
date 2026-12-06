"""P8：两部小系列评测数据（eval/data/series_mini.json）的离线检查。

数据本身要「有坑」：每个 forbidden 都真的写在它标的那一章原文里，前文全塞一定会把它带进来；
视图上下文一个都不带，而且正向对照（该继承的状态、备注、引入的配角）都在——否则零泄漏可能只是什么都没给。
"""
import pytest

from eval.series_iso import build, exposure, full_context, hits, load, table, view_context


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    data = load()
    return build(tmp_path_factory.mktemp("series") / "home", data), data


def test_every_trap_is_really_in_the_book(built):
    s, data = built
    for p in data["probes"]:
        for f in p["forbidden"]:
            text = s.chapters.text(s.chapters.current(f["src_ch"]))
            assert hits(text, [f]), (p["id"], f)


def test_view_context_has_no_leaks_and_keeps_what_it_should(built):
    s, data = built
    report = exposure(s, data)
    for pid, row in report.items():
        assert row["view"]["leaked"] == [], pid
        assert row["view"]["required_missing"] == [], pid
        assert len(row["full"]["leaked"]) == row["full"]["of"], pid      # 基线确实会踩到每一个坑
    assert sum(r["full"]["side_char"] for r in report.values()) >= 2
    assert sum(r["full"]["future"] for r in report.values()) >= 6
    assert "| rewrite_ch2 | view | 0 | 0 | 0/6 |" in table(report)


def test_side_character_comes_back_only_through_cast_import(built):
    s, data = built
    probe = next(p for p in data["probes"] if p["id"] == "new_ch8")
    ctx = view_context(s, probe)
    assert "柳青瓷" in ctx and "白鹤" in ctx            # 引入了：人和她在第一部的备注一起回来
    assert "赵铁柱" not in ctx and "赵铁柱" in full_context(s, probe)


def test_build_refuses_a_non_empty_home(tmp_path):
    (tmp_path / "studio.db").write_text("")
    with pytest.raises(ValueError, match="不是空目录"):
        build(tmp_path)
