"""评测主流程（不依赖 Inspect 也能跑；Inspect 版本见 inspect_task.py）。

  python -m eval.run --book D:\\novels\\demo --work D:\\novels\\demo-eval --n 30 --systems ours full_context chunk_rag
"""
import argparse
import asyncio
import json
from pathlib import Path

from eval.plant import choose, clone, load, make_plants, save
from eval.score import score
from eval.systems import SYSTEMS


async def run(studio, plants, names) -> dict:
    report = {}
    for name in names:
        system = SYSTEMS[name]()
        dets = {}
        for p in plants:
            try:
                dets[p.id] = await system.detect(studio, p)
            except Exception as e:  # 单条失败记下来，不让一条样本毁掉整次评测
                studio.db.log("eval_error", system=name, plant=p.id, error=repr(e))
                dets[p.id] = []
        report[name] = score(plants, dets)
    return report


def table(report) -> str:
    buckets = sorted({b for r in report.values() for b in r["recall"]})
    head = "| 系统 | " + " | ".join(f"recall {b}" for b in buckets) + " | recall 总 | 证据准确率 | 干扰项误报 |"
    lines = [head, "|" + "---|" * (len(buckets) + 4)]
    fmt = lambda k, n: f"{k}/{n}" if n else "—"
    for name, r in report.items():
        cells = [fmt(r["recall"][b]["hit"], r["recall"][b]["n"]) if b in r["recall"] else "—" for b in buckets]
        lines.append(f"| {name} | " + " | ".join(cells) +
                     f" | {fmt(r['recall_all']['hit'], r['recall_all']['n'])} | {fmt(r['evidence_acc']['ok'], r['evidence_acc']['n'])}"
                     f" | {fmt(r['distractor_fp']['fp'], r['distractor_fp']['n'])} |")
    return "\n".join(lines)


async def main():
    from dotenv import load_dotenv
    from novelstudio.kernel.llm import OpenAICompatLLM
    from novelstudio.machine import Studio
    ap = argparse.ArgumentParser()
    ap.add_argument("--book", required=True, help="成稿所在目录（只读）")
    ap.add_argument("--work", required=True, help="评测用的副本目录")
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--systems", nargs="+", default=list(SYSTEMS))
    args = ap.parse_args()
    load_dotenv()
    work = Path(args.work)
    if not (work / "studio.db").exists():
        clone(Path(args.book), work)
    studio = Studio(work, OpenAICompatLLM())
    plants_path = work / "plants.jsonl"
    if plants_path.exists():
        plants = load(plants_path)
    else:
        plants = await make_plants(studio, choose(studio, args.n, seed=args.seed))
        save(plants, plants_path)
    report = await run(studio, plants, args.systems)
    (work / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(table(report))


if __name__ == "__main__":
    asyncio.run(main())