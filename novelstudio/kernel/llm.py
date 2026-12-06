"""LLM 层：把 provider 的流式协议翻译成一条完整的 assistant message（async 版）。"""
import json
import os
from dataclasses import dataclass, field


@dataclass
class Reply:
    message: dict                      # {"role": "assistant", "content": ..., "tool_calls": [...]}
    finish_reason: str | None          # "stop" | "tool_calls" | "length" | ...
    prompt_tokens: int | None = None   # provider 报告的真实输入 token 数，用于触发压缩


class OpenAICompatLLM:
    """任何兼容 OpenAI Chat Completions 的服务（DeepSeek、Qwen、vLLM、Ollama...）。

    prefix 决定读哪组环境变量：前台对话用 LLM_*，后台的记忆抽取、反思用 BG_LLM_*。
    BG_LLM_* 没配时回退到 LLM_*，所以只配一套也能跑。"""

    def __init__(self, model=None, api_key=None, base_url=None, *, prefix="LLM", context_window=128_000):
        from openai import AsyncOpenAI

        def env(key):
            return os.environ.get(f"{prefix}_{key}") or os.environ[f"LLM_{key}"]
        self.model = model or env("MODEL_ID")
        self.client = AsyncOpenAI(api_key=api_key or env("API_KEY"), base_url=base_url or env("BASE_URL"))
        self.context_window = context_window

    async def stream(self, messages, tools, on_delta=lambda kind, text: None) -> Reply:
        kwargs = dict(model=self.model, messages=messages, stream=True,
                      stream_options={"include_usage": True})
        if tools:
            kwargs["tools"] = tools
        text, calls, finish, usage = [], {}, None, None
        async for chunk in await self.client.chat.completions.create(**kwargs):
            if chunk.usage:
                usage = chunk.usage
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            delta = choice.delta
            thinking = getattr(delta, "reasoning_content", None)  # DeepSeek 等推理模型的思考流
            if thinking:
                on_delta("thinking", thinking)
            if delta.content:
                text.append(delta.content)
                on_delta("text", delta.content)
            for tc in delta.tool_calls or []:  # tool call 的参数是分片到达的：按 index 拼接
                slot = calls.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function and tc.function.name:
                    slot["name"] += tc.function.name
                if tc.function and tc.function.arguments:
                    slot["arguments"] += tc.function.arguments
            if choice.finish_reason:
                finish = choice.finish_reason
        message = {"role": "assistant", "content": "".join(text) or None}
        if calls:
            message["tool_calls"] = [
                {"id": c["id"], "type": "function",
                 "function": {"name": c["name"], "arguments": c["arguments"]}}
                for _, c in sorted(calls.items())
            ]
        return Reply(message, finish, usage.prompt_tokens if usage else None)

    async def complete(self, messages, *, json_mode=False) -> str:
        """非流式的一次性调用：压缩摘要、记忆抽取、反思都走这里。
        json_mode 要求 prompt 里出现 "json" 字样（DeepSeek 和 OpenAI 都这样规定）。"""
        kwargs = dict(model=self.model, messages=messages)
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        r = await self.client.chat.completions.create(**kwargs)
        return r.choices[0].message.content or ""


def parse_json(text: str) -> dict:
    """模型偶尔会在 JSON 外面包一层 ```json 代码块，先剥掉再解析。"""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    return json.loads(text)


@dataclass
class FakeLLM:
    """测试用：按剧本返回，不联网。

    script 给 stream() 用，completions 给 complete() 用。条目可以是 dict / str，
    也可以是 callable(messages) -> dict | str，用来按请求内容动态应答。
    completions 本身也可以是一个 callable，此时每次 complete() 都调用它。"""
    script: list = field(default_factory=list)
    completions: list | object = None
    context_window: int = 128_000
    seen: list = field(default_factory=list)

    def _take(self, queue, messages):
        if callable(queue):
            return queue(messages)
        if not queue:
            raise AssertionError("FakeLLM 剧本用完了")
        item = queue.pop(0)
        return item(messages) if callable(item) else item

    async def stream(self, messages, tools, on_delta=lambda kind, text: None) -> Reply:
        self.seen.append(json.loads(json.dumps(messages, ensure_ascii=False)))  # 深拷贝快照
        item = self._take(self.script, messages)
        message = {"role": "assistant", **({"content": item} if isinstance(item, str) else item)}
        finish = message.pop("finish_reason", "tool_calls" if message.get("tool_calls") else "stop")
        if message.get("content"):
            on_delta("text", message["content"])
        return Reply(message, finish, prompt_tokens=None)

    async def complete(self, messages, *, json_mode=False) -> str:
        if self.completions is None:
            return "## Goal\n(fake summary)"
        item = self._take(self.completions, messages)
        return item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)