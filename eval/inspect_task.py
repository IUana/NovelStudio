"""Inspect AI 适配层：把植入样本包装成 Inspect 的 Task，好用它的日志查看器、并发和重跑。

  pip install inspect-ai
  inspect eval eval/inspect_task.py -T work=D:\\novels\\demo-eval -T system=ours

注意：
- 本机未安装 inspect_ai，这个文件没有自动化测试；它调用的 plant / systems / score 都有测试。
- 被评系统通过 Studio 自己的 LLM 客户端调用 DeepSeek，而不是 Inspect 的 model 层，
  所以 Inspect 日志里的 token 统计不包含这些调用；成本以 studio.db 的 llm_calls 表为准。
"""
import json
from dataclasses import asdict
from pathlib import Path

from inspect_ai import Task, task
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.model import ModelOutput
from inspect_ai.scorer import CORRECT, INCORRECT, Score, Target, accuracy, scorer, stderr
from inspect_ai.solver import Generate, TaskState, solver

from eval.plant import Plant, load
from eval.score import bucket, match
from eval.systems import SYSTEMS

_studios = {}


def _studio(work):
    if work not in _studios:
        from dotenv import load_dotenv
        from novelstudio.kernel.llm import OpenAICompatLLM
        from novelstudio.machine import Studio
        load_dotenv()
        _studios[work] = Studio(Path(work), OpenAICompatLLM())
    return _studios[work]


@solver
def run_system(work: str, system: str):
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        plant = Plant(**state.metadata["plant"])
        dets = await SYSTEMS[system]().detect(_studio(work), plant)
        state.metadata["detections"] = [asdict(d) for d in dets]
        state.output = ModelOutput.from_content(model=f"novelstudio/{system}",
                                                content=json.dumps(state.metadata["detections"], ensure_ascii=False))
        return state
    return solve


@scorer(metrics=[accuracy(), stderr()])
def planted():
    """violation：命中植入句算对；distractor：没有命中才算对。分桶和证据信息放进 metadata，汇总时再拆。"""
    async def score(state: TaskState, target: Target) -> Score:
        p = Plant(**state.metadata["plant"])
        hit = [d for d in state.metadata["detections"] if match(d["quote"], p.sentence)]
        ok = bool(hit) if p.kind == "violation" else not hit
        return Score(value=CORRECT if ok else INCORRECT,
                     metadata={"kind": p.kind, "bucket": bucket(p.distance),
                               "evidence_ok": any(d["src_ch"] == p.src_ch for d in hit)})
    return score


@task
def continuity(work: str, system: str = "ours"):
    plants = load(Path(work) / "plants.jsonl")
    samples = [Sample(id=p.id, input=f"第{p.tgt_ch}章植入样本 {p.id}", target=p.kind, metadata={"plant": asdict(p)})
               for p in plants]
    return Task(dataset=MemoryDataset(samples), solver=run_system(work, system), scorer=planted())