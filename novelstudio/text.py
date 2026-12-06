"""文本小工具：引句归一化与定位。证据校验、段落定位、评测打分都依赖这里，所以规则只写一处。"""
import re

_STRIP = re.compile(r"[\s\W_]+")  # 空白和标点全部去掉：模型引用原文时常把“”换成「」、漏掉逗号


def norm(text: str) -> str:
    return _STRIP.sub("", text or "")


def contains(haystack: str, quote: str, min_len: int = 4) -> bool:
    """引句太短（比如「他」「右手」）几乎处处命中，不能算证据。"""
    q = norm(quote)
    return len(q) >= min_len and q in norm(haystack)


def bigrams(text: str) -> set[str]:
    t = norm(text)
    return {t[i:i + 2] for i in range(len(t) - 1)} or ({t} if t else set())


def overlap(a: str, b: str) -> float:
    """两段文字的二元组重合度（相对较短的一段）。评测里用来判断「检出的引句」是否就是植入的那句。"""
    x, y = bigrams(a), bigrams(b)
    if not x or not y:
        return 0.0
    return len(x & y) / min(len(x), len(y))