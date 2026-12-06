"""跨部隔离评测（D43）的数据搭建与离线部分：两部小系列 → 每个探针视角下，「视图上下文」和「前文全塞」各漏了多少。

数据在 eval/data/series_mini.json：确定性地建库，不调模型（抽取结果直接写成增量，等于人工标注的 canon）。
两个上下文构造器回答同一个问题：「重写 / 新写第 ch 章时，Writer 收到什么」——
- view：系统真实用的 context pack（`build_pack`，按 canon_for(ch) 的视图过滤）；
- full：前文全塞，书里除本章以外所有定稿章节的原文按写作顺序拼起来（不知道哪部、哪个时间点）。

这里只量**输入侧**暴露（上下文里出现了几个 forbidden）。产出侧的评测（让 Writer 分别拿两种上下文写这一章，
数产出里的未来信息泄漏和别部配角出场）用同一个 `hits()` 打分，等植入矛盾的主评测跑完再做。

  python -m eval.series_iso --home <一个空的临时目录>
"""
import argparse
import json
from pathlib import Path

from novelstudio import hierarchy as h
from novelstudio.architect import apply_bible
from novelstudio.context import build_pack
from novelstudio.kernel.llm import FakeLLM
from novelstudio.machine import Studio

DATA = Path(__file__).parent / "data" / "series_mini.json"


def load(path=DATA) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _plan(c: dict) -> dict:
    return {"story_day": c["story_day"],
            "scenes": [{"id": "s1", "location": c["location"], "characters": c["characters"]}],
            "beats": [{"id": "b1", "scene": "s1", "text": c["summary"], "threads": []}]}


def build(home, data: dict | None = None, llm=None) -> Studio:
    """在 home（必须是空目录）建出两部都写完的工程。llm 默认是不联网的 FakeLLM：建库本身不需要模型。"""
    data = data or load()
    home = Path(home)
    if home.exists() and any(home.iterdir()):
        raise ValueError(f"{home} 不是空目录：评测只往全新的临时目录里建库")
    last = max(b["last_ch"] for b in data["books"])
    s = Studio(home, llm or FakeLLM(), n_chapters=last, target_chars=200, style_root=home / "styles")
    apply_bible(s, json.loads(json.dumps(data["bible"])))
    s._save_plan("bible", 0, data["bible"], approved=1)
    s._save_plan("outline", 0, {"chapters": [{"ch": c["ch"], "summary": c["summary"]} for c in data["chapters"]]},
                 approved=1)
    ids = {"b1": "b1"}
    for b in data["books"][1:]:
        ids[b["id"]] = h.add_book(s.db, b["title"])
    for b in data["books"]:
        h.set_book_range(s.db, ids[b["id"]], b["first_ch"], b["last_ch"])
    for e in data["side_characters"]:
        s.canon.add_entity(e["id"], "character", e["name"], tier="minor", scope="book", owner_id=ids[e["book"]])
    for c in data["chapters"]:
        h.set_active_volume(s.db, f"{ids[c['book']]}v1")
        s._save_plan("ch_plan", c["ch"], _plan(c), approved=1)
        vid = s.chapters.create(c["ch"], [{"scene": "s1", "text": t} for t in c["text"]], _plan(c)["scenes"])
        s.chapters.set_current(c["ch"], vid, final=True)
        paras = s.chapters.paragraphs(vid)
        for d in c["deltas"]:
            p = paras[d["p"]]
            s.canon.add_delta(c["ch"], d["entity"], d["slot"], "set", d["value"], d.get("key", ""), version=vid,
                              quote=p["text"][:12], pid=p["pid"])
        for n in c["notes"]:
            s.db.x("INSERT INTO notes(ch, version, entity, text, quote) VALUES (?,?,?,?,?)",
                   c["ch"], vid, n["entity"], n["text"], paras[n["p"]]["text"][:12])
        s.db.x("UPDATE chapters SET summary = ?, story_day = ? WHERE ch = ?", c["summary"], c["story_day"], c["ch"])
    for b in data["books"]:
        if b["cast_import"]:
            h.add_cast(s.db, ids[b["id"]], b["cast_import"])
    for t in data["threads"]:
        s.canon.add_thread(t["id"], t["title"], t["plant_ch"], t["payoff_ch"], scope=t.get("scope", "book"))
    for p in data["probes"]:
        if p["mode"] == "new":
            s._save_plan("ch_plan", p["ch"], p["plan"], approved=1)
    s.canon.replay()
    last_book = ids[data["books"][-1]["id"]]
    h.set_active_volume(s.db, f"{last_book}v1")
    s._set("CH_PLAN", ch=max(c["ch"] for c in data["chapters"]) + 1, round=0, version=None)
    return s


def view_context(studio, probe) -> str:
    return build_pack(studio, probe["ch"]).text


def full_context(studio, probe) -> str:
    """前文全塞：本章细纲 + 其余所有定稿章节的原文。细纲段和 view 共用，差别只在「前文以什么形式进来」。"""
    plan_block = build_pack(studio, probe["ch"]).text.split("\n\n## ")[0]
    others = [f"## 第{ch}章\n{studio.chapters.text(studio.chapters.current(ch))}"
              for ch in studio.chapters.finals() if ch != probe["ch"]]
    return plan_block + "\n\n# 前文全文\n" + "\n\n".join(others)


SYSTEMS = {"view": view_context, "full": full_context}


def hits(text: str, items) -> list:
    """items 的每一项是一组写法（list[str]），或带 surface 字段的 forbidden 条目；任一写法出现就算命中。"""
    out = []
    for it in items:
        forms = it["surface"] if isinstance(it, dict) else it
        if any(f in text for f in forms):
            out.append(it)
    return out


def exposure(studio, data: dict | None = None) -> dict:
    """{probe_id: {system: {"future": n, "side_char": n, "of": 总数, "required_missing": [...]}}}"""
    data = data or load()
    report = {}
    for p in data["probes"]:
        row = {}
        for name, fn in SYSTEMS.items():
            text = fn(studio, p)
            leaked = hits(text, p["forbidden"])
            row[name] = {"future": sum(i["type"] == "future" for i in leaked),
                         "side_char": sum(i["type"] == "side_char" for i in leaked),
                         "of": len(p["forbidden"]),
                         "leaked": [i["surface"][0] for i in leaked],
                         "required_missing": [r[0] for r in p["required"] if not hits(text, [r])],
                         "chars": len(text)}
        report[p["id"]] = row
    return report


def table(report: dict) -> str:
    lines = ["| 探针 | 系统 | 未来信息 | 别部配角 | 暴露/应拦 | 漏掉的正向对照 | 上下文字数 |", "|---|---|---|---|---|---|---|"]
    for pid, row in report.items():
        for name, r in row.items():
            lines.append(f"| {pid} | {name} | {r['future']} | {r['side_char']} | {len(r['leaked'])}/{r['of']} "
                         f"| {'、'.join(r['required_missing']) or '—'} | {r['chars']} |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="两部小系列的跨部隔离：输入侧暴露（离线，不调模型）")
    ap.add_argument("--home", required=True, help="空的临时目录，用来建评测库")
    args = ap.parse_args()
    print(table(exposure(build(args.home))))


if __name__ == "__main__":
    main()
