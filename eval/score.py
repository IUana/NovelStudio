"""打分：检出是否命中植入句、证据章节对不对、干扰项有没有被误报。样本少，所以每个比例都带 Wilson 区间。"""
import math

from novelstudio.text import overlap


def match(quote: str, sentence: str, threshold=0.5) -> bool:
    return bool(quote) and overlap(quote, sentence) >= threshold


def bucket(distance: int) -> str:
    return "≤5" if distance <= 5 else "6–20" if distance <= 20 else ">20"


def wilson(k: int, n: int, z=1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def score(plants, detections: dict[str, list]) -> dict:
    """detections：plant.id → 该系统在这个植入版本上的检出列表。"""
    rec: dict[str, list[int]] = {}
    hits = ev_ok = dis_n = dis_fp = other = 0
    for p in plants:
        dets = detections.get(p.id, [])
        matched = [d for d in dets if match(d.quote, p.sentence)]
        other += len(dets) - len(matched)   # 没命中植入句的检出：可能是误报，也可能是成稿里本来就有的矛盾，单独报告
        if p.kind == "violation":
            b = rec.setdefault(bucket(p.distance), [0, 0])
            b[1] += 1
            if matched:
                b[0] += 1
                hits += 1
                ev_ok += any(d.src_ch == p.src_ch for d in matched)
        else:
            dis_n += 1
            dis_fp += bool(matched)
    n_vio = sum(b[1] for b in rec.values())
    return {
        "recall": {k: {"hit": v[0], "n": v[1], "ci": wilson(*v)} for k, v in sorted(rec.items())},
        "recall_all": {"hit": hits, "n": n_vio, "ci": wilson(hits, n_vio)},
        "evidence_acc": {"ok": ev_ok, "n": hits, "ci": wilson(ev_ok, hits)},
        "distractor_fp": {"fp": dis_fp, "n": dis_n, "ci": wilson(dis_fp, dis_n)},
        "other_flags_per_sample": other / len(plants) if plants else 0.0,
    }