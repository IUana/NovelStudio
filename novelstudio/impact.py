"""改设定的影响分析与修复（D20、D21）。

影响分析 = 用新 canon 对后续定稿章节重跑检测。没有单独维护「哪段引用了哪条事实」的依赖图：
依赖图要靠抽取来建，抽取会漏，图就会漏；而检测器本来就要做准，复用它最省、口径也最统一。

修复 = 从最早受影响的章节开始，按故事顺序（seq，D36）单向扫一遍：检测 → patch → 重抽 → 重放 → 下一章。
部内不支持倒叙，第 j 章只依赖故事上在它之前的章节，所以扫一遍一定收敛，不会出现 A 改了 B、B 又改了 A 的振荡。
"""
from dataclasses import asdict

from .detect import detect
from .workers import run_worker
from .writer import PATCH, patch_task


def manual_facts_at(studio, ch) -> list:
    """本章自己的手动裁定也是约束：把第 1 章的「右手」改成「左手」后，第 1 章正文本身也要对得上。"""
    return studio.db.q("SELECT f.* FROM facts f JOIN deltas d ON d.id = f.id "
                       "WHERE d.source = 'manual' AND d.ch = ? AND d.void = 0", ch)


async def _blocking(studio, ch, vid):
    cands = await detect(studio, ch, vid, extra_facts=manual_facts_at(studio, ch), editorial_checks=False)
    return [c for c in cands if c.blocking]


async def change_setting(studio, change: dict) -> dict:
    """change = {"void": [delta_id], "add": [{"ch","entity","slot","key","op","value"}], "reason": "..."}"""
    canon = studio.canon
    with studio.db.tx():
        for did in change.get("void", []):
            canon.void(did, change.get("reason", "manual"))
        for a in change.get("add", []):
            canon.add_delta(a["ch"], a["entity"], a["slot"], a.get("op", "set"), a.get("value"), a.get("key", ""),
                            source="manual", quote=change.get("reason"))
        canon.replay()
    chs = [canon.delta(d)["ch"] for d in change.get("void", [])] + [a["ch"] for a in change.get("add", [])]
    # 「最早」按故事顺序取：改前传第 60 章，影响的是它之后的一切，包括章号更小的第一部。
    # 改设定集（ch ≤ 0）时 from_ch = 0，表示从时间线起点扫起。不能夹到 1：from_ch 会原样传给 sweep，
    # 而时间线更早的前传，seq 比第 1 章还小
    from_ch = max(0, min(chs, key=canon.seq_fn())) if chs else 0
    return {"from_ch": from_ch, "chapters": await scan(studio, from_ch)}


def affected_chapters(studio, from_ch) -> list[int]:
    """故事顺序上在 from_ch 及之后的定稿章节，按故事顺序排列（D21、D36）。from_ch ≤ 0 表示从时间线起点开始。
    单部项目里 seq 与章号同序，结果等于 finals(from_ch)。"""
    seq = studio.canon.seq_fn()
    finals = studio.chapters.finals()
    start = seq(from_ch) if from_ch > 0 else min(map(seq, finals), default=0)
    return sorted((c for c in finals if seq(c) >= start), key=seq)


async def scan(studio, from_ch) -> list[dict]:
    """只读：列出受影响的章节、段落和原因。不改任何东西。"""
    rows = []
    for ch in affected_chapters(studio, from_ch):
        vid = studio.chapters.current(ch)
        found = await _blocking(studio, ch, vid)
        if found:
            rows.append({"ch": ch, "version": vid, "issues": [asdict(c) for c in found]})
    return rows


async def sweep(studio, from_ch, decisions: dict[int, str]) -> list[dict]:
    """decisions：章节 → auto（自动 patch）/ manual（作者自己改）/ keep（保留）。没写的章节按 manual 处理，只报告不动手。"""
    results = []
    for ch in affected_chapters(studio, from_ch):
        vid = studio.chapters.current(ch)
        found = await _blocking(studio, ch, vid)  # 每章都用「前面已经修好之后」的最新 canon 重新检测
        if not found:
            results.append({"ch": ch, "status": "clean"})
            continue
        choice = decisions.get(ch, decisions.get(str(ch), "manual"))
        if choice != "auto":
            results.append({"ch": ch, "status": choice, "issues": len(found)})
            continue
        issues = [{"message": c.message, "proposal": f"改写这段，使它与修改后的设定一致：{c.message}",
                   "pids": c.pids, "fact_ids": c.fact_ids} for c in found]
        out = await run_worker(studio, PATCH, patch_task(studio, ch, vid, issues), task_id=f"impact-ch{ch}-v{vid}")
        new = studio.chapters.patch(vid, {p["pid"]: p["text"] for p in out["patches"]}, reason="impact")
        await studio.refinalize(ch, new)
        results.append({"ch": ch, "status": "patched", "version": new, "issues": len(found)})
    return results