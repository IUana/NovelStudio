"""所有模型调用的出入口：记账、硬预算、JSON 调用。

100 章无人值守跑一晚，最怕的不是报错，而是某个循环悄悄烧掉一大笔钱。
所以预算检查放在最底层：任何调用超出预算都会抛 BudgetExceeded，状态机停在当前步骤，第二天可以接着跑。
"""
import json

from .kernel.llm import parse_json


class BudgetExceeded(Exception):
    pass


class Metered:
    """包一层真实 LLM（或 FakeLLM）。字符数粗估 token：中文大约 1–1.5 字/token，报表只看相对量。"""

    def __init__(self, llm, db, budget_chars: int | None = None):
        self.llm, self.db, self.budget = llm, db, budget_chars

    @property
    def context_window(self):
        return self.llm.context_window

    def spent(self) -> int:
        row = self.db.one("SELECT COALESCE(SUM(chars_in + chars_out), 0) AS n FROM llm_calls")
        return row["n"]

    def _check(self):
        if self.budget is not None and self.spent() >= self.budget:
            raise BudgetExceeded(f"已用 {self.spent()} 字符，超过预算 {self.budget}")

    def _record(self, purpose, messages, out):
        self.db.x("INSERT INTO llm_calls(purpose, chars_in, chars_out, ts) VALUES (?,?,?,?)", purpose,
                  len(json.dumps(messages, ensure_ascii=False)), len(out or ""), self.db.clock())

    async def complete(self, messages, *, json_mode=False, purpose="complete") -> str:
        self._check()
        out = await self.llm.complete(messages, json_mode=json_mode)
        self._record(purpose, messages, out)
        return out

    async def stream(self, messages, tools, on_delta=lambda kind, text: None):
        self._check()
        reply = await self.llm.stream(messages, tools, on_delta=on_delta)
        self._record("agent", messages, json.dumps(reply.message, ensure_ascii=False))
        return reply


async def ask_json(llm, system: str, user: str, *, purpose: str, retries: int = 1) -> dict:
    """结构化单次调用（检测器、抽取器、Router 用）。解析失败就把错误告诉模型重来一次，再失败才抛出。"""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    for attempt in range(retries + 1):
        if isinstance(llm, Metered):
            text = await llm.complete(messages, json_mode=True, purpose=purpose)
        else:
            text = await llm.complete(messages, json_mode=True)
        try:
            data = parse_json(text)
            if isinstance(data, dict):
                return data
            err = "顶层必须是 JSON 对象"
        except (json.JSONDecodeError, ValueError) as e:
            err = str(e)
        messages += [{"role": "assistant", "content": text},
                     {"role": "user", "content": f"上面的输出不是合法 JSON（{err}）。只输出 JSON 对象，不要任何解释。"}]
    raise ValueError(f"{purpose}: 模型连续 {retries + 1} 次没有输出合法 JSON")