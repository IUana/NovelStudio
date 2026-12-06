"""三个被评系统：ours（canon + 检测流水线）· full_context（前文全塞）· chunk_rag（前文切块检索）。

三者回答同一个问题：「这一章（植入后的版本）和前文有哪些矛盾？给出本章引句和源章节。」
两个 baseline 用同一个模型、同样的输出格式，差别只在「前文以什么形式进入上下文」。
"""
import hashlib
from dataclasses import dataclass

import numpy as np

from novelstudio.detect import detect
from novelstudio.llmio import ask_json
from novelstudio.text import bigrams


@dataclass
class Detection:
    quote: str
    src_ch: int | None


BASELINE_FORMAT = """输出 JSON：{"contradictions":[{"quote":"本章里与前文矛盾的那一句（逐字摘抄）","src_ch":前文出处的章节号,"why":""}]}
没有矛盾就输出 {"contradictions":[]}。注意：本章里先写出合法变化（如伤愈）再使用的，不算矛盾。"""


class Ours:
    name = "ours"

    async def detect(self, studio, plant) -> list[Detection]:
        cands = await detect(studio, plant.tgt_ch, plant.version, editorial_checks=False)
        out = []
        for c in cands:
            if not c.blocking or not c.quote:
                continue
            f = studio.canon.fact(c.fact_ids[0]) if c.fact_ids else None
            out.append(Detection(c.quote, max(f["from_ch"], 1) if f else None))
        return out


def _previous(studio, tgt_ch) -> list[tuple[int, str]]:
    return [(ch, studio.chapters.text(studio.chapters.current(ch))) for ch in studio.chapters.finals() if ch < tgt_ch]


async def _ask(studio, marker, background, target, purpose) -> list[Detection]:
    data = await ask_json(studio.llm, f"[task:{marker}]\n你是连续性审校员，找出「本章」与前文的矛盾。\n{BASELINE_FORMAT}",
                          f"## 前文\n{background}\n\n## 本章\n{target}", purpose=purpose)
    out = []
    for c in data.get("contradictions", []):
        try:
            src = int(c.get("src_ch")) if c.get("src_ch") is not None else None
        except (TypeError, ValueError):
            src = None
        out.append(Detection(c.get("quote", ""), src))
    return out


class FullContext:
    """前文按章拼接；超出预算时从最早的章节开始丢——这正是长书上 full-context 的真实处境。"""
    name = "full_context"

    def __init__(self, budget_chars=170_000):
        self.budget = budget_chars

    def background(self, studio, tgt_ch) -> str:
        parts, used = [], 0
        for ch, text in reversed(_previous(studio, tgt_ch)):
            block = f"### 第{ch}章\n{text}"
            if used + len(block) > self.budget:
                break
            parts.append(block)
            used += len(block)
        return "\n\n".join(reversed(parts))

    async def detect(self, studio, plant):
        return await _ask(studio, "fullctx", self.background(studio, plant.tgt_ch),
                          studio.chapters.text(plant.version), "baseline_full")


class HashEmbedder:
    """测试和离线评测用的二元组哈希向量。正式评测换成真实 embedding 接口（EMB_*）。"""

    def __init__(self, dim=512):
        self.dim = dim

    async def embed(self, texts):
        m = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            for g in bigrams(t):
                m[i, int(hashlib.md5(g.encode("utf-8")).hexdigest(), 16) % self.dim] += 1
        n = np.linalg.norm(m, axis=1, keepdims=True)
        return m / np.where(n == 0, 1, n)


class ChunkRAG:
    """前文按段落切块；用本章每一段去检索 top-k，合并去重后交给模型。"""
    name = "chunk_rag"

    def __init__(self, embedder=None, k=4, max_chunks=40):
        self.emb, self.k, self.max_chunks = embedder or HashEmbedder(), k, max_chunks

    async def retrieve(self, studio, tgt_ch, target_vid) -> list[tuple[int, str]]:
        chunks = [(ch, p["text"]) for ch in studio.chapters.finals() if ch < tgt_ch
                  for p in studio.chapters.paragraphs(studio.chapters.current(ch))]
        if not chunks:
            return []
        queries = [p["text"] for p in studio.chapters.paragraphs(target_vid)]
        c = await self.emb.embed([t for _, t in chunks])
        q = await self.emb.embed(queries)
        picked: list[int] = []
        for row in q @ c.T:
            for i in np.argsort(-row)[: self.k]:
                if int(i) not in picked:
                    picked.append(int(i))
        return [chunks[i] for i in sorted(picked[: self.max_chunks])]

    async def detect(self, studio, plant):
        hits = await self.retrieve(studio, plant.tgt_ch, plant.version)
        background = "\n".join(f"[第{ch}章] {t}" for ch, t in hits)
        return await _ask(studio, "rag", background, studio.chapters.text(plant.version), "baseline_rag")


SYSTEMS = {"ours": Ours, "full_context": FullContext, "chunk_rag": ChunkRAG}