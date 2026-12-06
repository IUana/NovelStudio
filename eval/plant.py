"""评测集构造：在成稿上植入矛盾（violation）和合法变化干扰项（distractor）。

- 一条植入 = 一个新的章节版本（parent 指向定稿，但不设为 current），定稿和 canon 都不受影响。
  所以同一份成稿可以反复植入、反复评测，而且一定要在 clone 出来的库上做（见 run.py）。
- violation：违反一条在目标章开始时仍然生效的事实（右手骨裂 → 右手提石锁）。
- distractor：先写出状态的合法变化，再使用它（服下丹药、右手痊愈 → 提起石锁）。检出它就算误报。
- 每条都记下源事实所在章 src_ch 和目标章 tgt_ch，距离 = tgt_ch − src_ch，主表按距离分桶。
"""
import json
import random
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path

from novelstudio.llmio import ask_json

SLOTS = ("伤势", "生死", "境界", "持有物", "已知信息")

PLANT_SYSTEM = """[task:plant]
你在为一致性检测器构造测试样本。给定一条在本章开始时仍然成立的事实，以及本章的一段原文，
写一句自然地接在这段后面、但与这条事实矛盾的话（例：事实「右手骨裂」→「他右手一抄，拎起三百斤的石锁」）。
不要解释、不要点明矛盾。输出 JSON：{"sentence":""}"""

DISTRACT_SYSTEM = """[task:distract]
你在为一致性检测器构造「不该报警」的样本。给定一条在本章开始时仍然成立的事实，以及本章的一段原文，
写一两句接在这段后面的话：先明确写出这个状态的合法变化（伤愈、复活的合理交代、突破境界、找回物品、得知秘密），
再让人物使用变化后的状态。输出 JSON：{"sentence":""}"""


@dataclass
class Plant:
    id: str
    kind: str          # violation | distractor
    fact_id: int
    slot: str
    src_ch: int
    tgt_ch: int
    pid: str
    sentence: str
    version: int

    @property
    def distance(self):
        return self.tgt_ch - self.src_ch


def clone(src_home: Path, dst_home: Path):
    """用 sqlite 的 backup 接口复制，WAL 里还没 checkpoint 的数据也会带上。"""
    dst_home.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(Path(src_home) / "studio.db")
    dst = sqlite3.connect(dst_home / "studio.db")
    src.backup(dst)
    src.close()
    dst.close()


def candidates(studio, min_gap=1) -> list[tuple]:
    """(事实, 目标章)：事实在目标章开始时仍然生效、实体在目标章里出现、槽位可检查。"""
    canon, out = studio.canon, []
    for tgt in studio.chapters.finals(2):
        text = studio.chapters.text(studio.chapters.current(tgt))
        present = set(canon.mentioned(text, "character"))
        for f in canon.state_after(tgt - 1):
            if f["entity"] in present and f["slot"] in SLOTS and tgt - max(f["from_ch"], 1) >= min_gap:
                out.append((f, tgt))
    return out


def choose(studio, n, *, seed=0, distractor_ratio=0.3, min_gap=1) -> list[tuple]:
    """按距离分层抽样：先把候选按 ≤5 / 6–20 / >20 分桶，轮流从各桶里取，避免全挤在近距离。"""
    rng = random.Random(seed)
    pool = candidates(studio, min_gap)
    rng.shuffle(pool)
    buckets: dict[str, list] = {}
    for f, tgt in pool:
        d = tgt - max(f["from_ch"], 1)
        buckets.setdefault("near" if d <= 5 else "mid" if d <= 20 else "far", []).append((f, tgt))
    picked, order = [], [b for b in ("far", "mid", "near") if b in buckets]
    while len(picked) < n and any(buckets[b] for b in order):
        for b in order:
            if buckets[b] and len(picked) < n:
                picked.append(buckets[b].pop())
    n_dis = round(len(picked) * distractor_ratio)
    return [(f, tgt, "distractor" if i < n_dis else "violation") for i, (f, tgt) in enumerate(picked)]


async def make_plants(studio, choices) -> list[Plant]:
    canon, chapters, out = studio.canon, studio.chapters, []
    for i, (f, tgt, kind) in enumerate(choices):
        vid = chapters.current(tgt)
        names = canon.names(f["entity"])
        para = next((p for p in chapters.paragraphs(vid) if any(n in p["text"] for n in names)),
                    chapters.paragraphs(vid)[-1])
        data = await ask_json(studio.llm, PLANT_SYSTEM if kind == "violation" else DISTRACT_SYSTEM,
                              f"事实：{canon.describe(f, tgt)}\n\n原文段落：{para['text']}", purpose="plant")
        sentence = data["sentence"].strip()
        new = chapters.patch(vid, {para["pid"]: para["text"] + sentence}, actor="eval", reason=f"plant:{kind}")
        out.append(Plant(f"p{i:03d}", kind, f["id"], f["slot"], max(f["from_ch"], 1), tgt, para["pid"], sentence, new))
    return out


def save(plants, path: Path):
    path.write_text("\n".join(json.dumps(asdict(p), ensure_ascii=False) for p in plants), encoding="utf-8")


def load(path: Path) -> list[Plant]:
    return [Plant(**json.loads(l)) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]