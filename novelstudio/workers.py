"""Worker：Super-agent 里「执行」的那一层。

借鉴 DeepSeek Super-agent 的 Router / Worker 分工，但只取「隔离」这一半：
- 每个任务一个全新 session（D2）：角色 system prompt + typed 任务输入 + 工具白名单。
  跨章节的信息只能通过 canon 进来，不能靠聊天历史；这也正是长期记忆存在的理由。
- 输出必须通过 submit 工具提交，参数就是 typed 契约；validate 不通过时抛 ToolError，
  模型会在同一个 session 里看到错误原文并重新提交。
- worker 不和人说话，也不读别的 worker 的 session（不变量 5）。和人说话的只有 Router。
"""
import json
from dataclasses import dataclass, field
from typing import Callable

from .kernel.agent import Agent
from .kernel.session import Session
from .kernel.tools import Tool, ToolError, params


class WorkerError(Exception):
    pass


@dataclass
class Role:
    name: str
    system: str
    submit: str                       # 提交工具名
    schema: dict                      # 提交工具的参数 schema = 输出契约
    validate: Callable[[dict, dict], None] = lambda out, task: None
    tools: tuple[str, ...] = ()       # 工具白名单（只读 canon 工具）
    max_steps: int = 10
    description: str = "提交最终结果。必须调用一次；只有这个工具的参数会被系统采纳。"
    extra: dict = field(default_factory=dict)


async def run_worker(studio, role: Role, task: dict, *, task_id: str) -> dict:
    db = studio.db
    # 崩溃后重试同一任务也开新 session：不继承上次半截的上下文，旧日志留着做审计
    attempt = 1
    while (path := studio.home / "sessions" / f"{task_id}-{role.name}-{attempt}.jsonl").exists():
        attempt += 1
    session = Session(path, clock=db.clock)
    result: dict = {}

    def submit(**out):
        check_schema(role.schema, out)
        role.validate(out, task)
        result.clear()
        result.update(out)
        return "已提交并通过校验。不要再调用工具，用一句话结束。"

    tools = {n: studio.toolbox[n] for n in role.tools}
    tools[role.submit] = Tool(role.submit, role.description, role.schema, submit)
    system = f"[role:{role.name}]\n{role.system}"
    agent = Agent(studio.llm, tools, session, system, max_steps=role.max_steps, name=role.name)
    await agent.run("<task>\n" + json.dumps(task, ensure_ascii=False, indent=1) + "\n</task>", from_user=False)
    db.x("INSERT INTO sessions(role, task, path, ok, created_at) VALUES (?,?,?,?,?)",
         role.name, task_id, str(path), int(bool(result)), db.clock())
    if not result:
        raise WorkerError(f"{role.name} 在 {role.max_steps} 步内没有提交合法结果（session: {path.name}）")
    return dict(result)


def make_toolbox(studio) -> dict[str, Tool]:
    """worker 能用的只读工具。每个工具都要求带上 ch：只能看「写到第 ch 章时」的世界，防止看到未来。"""
    canon, chapters = studio.canon, studio.chapters

    def scoped(ch: int):
        """工具的视图跟随状态机当前处理的章（studio.work_ch），不信任模型传来的 ch 去决定「写的是哪一部」。"""
        return studio.canon_for(studio.work_ch or ch + 1)

    def lookup_entity(name: str, ch: int) -> str:
        canon = scoped(ch)
        eid = canon.resolve(name)
        if not eid:
            raise ToolError(f"没有叫「{name}」的实体。实体名以设定集为准")
        facts = canon.state_after(ch, eid)
        lines = [f"{canon.label(eid)}（{eid}）在第 {ch} 章结束时的状态："]
        lines += [f"- #{f['id']} {canon.describe(f, ch)}" for f in facts] or ["- （没有记录）"]
        notes = studio.db.q("SELECT n.* FROM notes n JOIN chapters c ON c.ch = n.ch AND c.current = n.version "
                            "WHERE n.entity = ? ORDER BY n.id DESC", eid)
        seq = canon.seq_fn()   # 先按视图过滤、再按故事顺序取最近 5 条；章号大的前传也可能「已发生」
        notes = sorted((n for n in notes if canon.past_ch(n["ch"], ch)), key=lambda n: seq(n["ch"]), reverse=True)[:5]
        lines += [f"- 备注（第{n['ch']}章）：{n['text']}" for n in notes]
        return canon.scrub("\n".join(lines))   # 备注、引句里可能点名视图外的人（D43）

    def get_fact(fact_id: int) -> str:
        c = studio.canon_for(studio.work_ch) if studio.work_ch else canon
        f = canon.fact(fact_id)
        if f and c.entity(f["entity"]) is None:
            f = None   # 视图里不可见的实体，等同于不存在
        if f and studio.work_ch and not c.view.fact_past(f["from_ch"], studio.work_ch - 1):
            f = None   # 编号是可猜的：时间线上还没发生的事实（后传、本部后面的章）也等同于不存在（D43）
        if not f:
            raise ToolError(f"没有 #{fact_id} 这条事实")
        d = canon.delta(fact_id)
        src = f"原文：「{d['quote']}」（{d['pid']}）" if d and d["quote"] else f"来源：{d['source'] if d else '?'}"
        return c.scrub(f"#{fact_id} {canon.describe(f)}\n{src}")

    def read_paragraph(pid: str) -> str:
        row = studio.db.one("SELECT p.text, v.ch FROM paragraphs p JOIN versions v ON v.id = p.version "
                            "JOIN chapters c ON c.ch = v.ch AND c.current = v.id WHERE p.pid = ?", pid)
        if row and studio.work_ch and row["ch"] != studio.work_ch:
            c = studio.canon_for(studio.work_ch)
            if not c.past_ch(row["ch"], studio.work_ch - 1):
                row = None   # pid 形如 p003-001，可猜：未来的章、别部（episodic / 更晚）的段落不给读（D43）
        if not row:
            raise ToolError(f"当前定稿里没有段落 {pid}")
        # 前作原文可以读（sequential 继承内容），但没引入的配角名要抹掉（D43）
        c = studio.canon_for(studio.work_ch) if studio.work_ch else canon
        return c.scrub(f"[第{row['ch']}章 {pid}] {row['text']}")

    def search_canon(query: str, ch: int) -> str:
        """很朴素的检索：章节摘要和备注里按关键词命中。结构化状态请用 lookup_entity。"""
        terms = [t for t in query.split() if t] or [query]
        hits = []
        canon = scoped(ch)
        seq, scrub = canon.seq_fn(), canon.scrubber()
        summaries = [r for r in studio.db.q("SELECT ch, summary FROM chapters WHERE final = 1")
                     if canon.past_ch(r["ch"], ch)]
        for r in sorted(summaries, key=lambda r: seq(r["ch"])):
            text = scrub(r["summary"])   # 先抹再匹配：搜视图外的名字不能靠「命中了」确认此人存在（D43）
            if text and any(t in text for t in terms):
                hits.append(f"第{r['ch']}章摘要：{text}")
        for n in studio.db.q("SELECT n.* FROM notes n JOIN chapters c ON c.ch = n.ch AND c.current = n.version "
                             "ORDER BY n.id"):
            text = scrub(n["text"])
            if canon.past_ch(n["ch"], ch) and (not n["entity"] or canon.entity(n["entity"])) \
                    and any(t in text for t in terms):
                hits.append(f"第{n['ch']}章备注（{canon.label(n['entity'])}）：{text}")
        return "\n".join(hits[:12]) or "没有命中。"

    tools = [
        Tool("lookup_entity", "查询某个实体在第 ch 章结束时的全部生效状态（带事实编号）和最近的备注。",
             params(["name", "ch"], name="string", ch="integer"), lookup_entity, read_only=True),
        Tool("get_fact", "按编号查一条事实，以及它的原文出处。", params(["fact_id"], fact_id="integer"),
             get_fact, read_only=True),
        Tool("read_paragraph", "读当前定稿里的某一段（按 pid）。", params(["pid"], pid="string"),
             read_paragraph, read_only=True),
        Tool("search_canon", "在第 ch 章及之前的章节摘要和备注里按关键词搜索（空格分隔多个词）。",
             params(["query", "ch"], query="string", ch="integer"), search_canon, read_only=True),
    ]
    return {t.name: t for t in tools}


def obj(required=(), **props) -> dict:
    """比 kernel.params 多支持嵌套：值可以直接写完整的 JSON Schema。"""
    return {"type": "object", "required": list(required),
            "properties": {k: (v if isinstance(v, dict) else {"type": v}) for k, v in props.items()}}


def arr(item) -> dict:
    return {"type": "array", "items": item if isinstance(item, dict) else {"type": item}}


def check_schema(schema: dict, val, path: str = "参数"):
    """模型偶尔会漏填 JSON Schema 里的 required 字段或给错类型；在 submit 里拦成 ToolError 让模型原地重交，避免外层 KeyError。"""
    if "enum" in schema:
        if val not in schema["enum"]:
            raise ToolError(f"{path} 必须是 {schema['enum']} 之一，实际收到：{val!r}")
        return
    t = schema.get("type")
    if t == "object":
        if not isinstance(val, dict):
            raise ToolError(f"{path} 必须是对象")
        for k in schema.get("required", ()):
            if k not in val or val[k] is None:
                raise ToolError(f"{path} 缺少必填字段 {k!r}")
        props = schema.get("properties", {})
        for k, v in val.items():
            if k in props and v is not None:
                check_schema(props[k], v, f"{path}.{k}")
    elif t == "array":
        if not isinstance(val, list):
            raise ToolError(f"{path} 必须是数组")
        item_s = schema.get("items")
        if item_s:
            for idx, item in enumerate(val):
                check_schema(item_s, item, f"{path}[{idx}]")
    elif t == "string" and not isinstance(val, str):
        raise ToolError(f"{path} 必须是字符串")
    elif t == "integer" and (isinstance(val, bool) or not isinstance(val, int)):
        raise ToolError(f"{path} 必须是整数")