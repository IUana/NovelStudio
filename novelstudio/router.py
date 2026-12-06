"""Producer / Router（D3）：系统里唯一和作者说话的组件，而且从不自己执行任务。

借鉴 DeepSeek Super-agent 的 Router：只负责「理解 + 分发」，执行交给 worker。这里再收紧一步：
- LLM 只做「分类 + 填槽」，意图是封闭的 5 个；
- query 的答案由代码从 canon 里查出来，不让模型复述，所以不会答错状态；
- 改动类意图只生成预览、写进 tasks 表（status=proposed），作者确认后才变成 queued，由 worker 进程执行；
- 每次路由决策都写日志，事后可以审计「它把哪句话理解成了什么」。
"""
import json

from .canon import SLOTS
from .impact import change_setting, scan, sweep
from .kernel.tools import ToolError
from .llmio import ask_json
from .architect import OUTLINE
from .style import mount_style_asset, revise_style
from .workers import run_worker
from .writer import PATCH, patch_task

SYSTEM = """[task:router]
你是 AI Novel Studio 的 Router：把作者的一句话翻译成一个意图和槽位，输出 JSON。你不执行任何操作。
意图（只能选一个）：
- query：查询人物/设定的当前状态。槽位：entity（名字）, slot（可选，槽位名）, ch（可选，查第几章结束时）
- change_setting：修改已写章节里的设定。槽位：entity, slot, ch（这条设定出现在第几章）,
  old_key（可选，要替换的部位/物品等）, key（可选，新的部位/物品等）, value（可选，新值）
- rewrite：按要求重写某个已定稿章节或其中几段。槽位：ch, pids（可选，段落编号列表）, instruction
- adjust_outline：调整还没写的章节的粗纲。槽位：from_ch, instruction
- adjust_style：调整后续章节的写作风格/人物口吻，或切换/融合文风资产库中的某位作家/文风卡。
  槽位：instruction（修改意见或风格要求）, asset_name（可选，作家名或文风卡名，如“东野圭吾”“江南”“龙族”）,
  blend（可选布尔值，切换文风卡时是否保留既有角色口吻与人称做融合，默认 true）
- control：暂停/继续生产，或切换写作模式。槽位：action（pause、resume、auto 或 gated；
  auto=自动值守，常规审批自动通过；gated=人机协作，每个审批点都停下等作者确认）
槽位只能从：{slots} 里选。信息不够时 intent 填 clarify，并在 question 里用一句话反问。
格式：{{"intent":"","slots":{{}},"question":""}}"""


class Router:
    def __init__(self, studio):
        self.studio = studio

    def _clarify(self, question):
        return {"type": "clarify", "question": question}

    def _propose(self, kind, payload, preview) -> dict:
        db = self.studio.db
        tid = db.x("INSERT INTO tasks(kind, payload, preview, status, created_at) VALUES (?,?,?,?,?)", kind,
                   json.dumps(payload, ensure_ascii=False), preview, "proposed", db.clock()).lastrowid
        return {"type": "proposal", "task_id": tid, "preview": preview}

    def _entity(self, slots):
        eid = self.studio.canon.resolve(slots.get("entity", ""))
        if not eid:
            raise ToolError(f"设定里没有叫「{slots.get('entity')}」的人物或事物，能换个叫法吗？")
        return eid

    def _last_final(self):
        finals = self.studio.chapters.finals()
        return finals[-1] if finals else 0

    async def handle(self, utterance: str) -> dict:
        s = self.studio
        m = s.machine()
        ctx = f"当前进度：第 {m['ch']} 章，状态 {m['state']}；已定稿到第 {self._last_final()} 章。"
        data = await ask_json(s.llm, SYSTEM.format(slots="、".join(SLOTS)), f"{ctx}\n\n作者：{utterance}",
                              purpose="router")
        intent, slots = data.get("intent"), data.get("slots") or {}
        s.db.log("router", utterance=utterance, intent=intent, slots=slots)
        handler = getattr(self, f"_i_{intent}", None) if intent in INTENTS else None
        if handler is None:
            return self._clarify(data.get("question") or "没太明白，你是想查设定、改设定、重写章节，还是调整大纲？")
        try:
            return await handler(slots, utterance)
        except ToolError as e:
            return self._clarify(str(e))

    async def _i_query(self, slots, utterance):
        eid = self._entity(slots)
        ch = int(slots.get("ch") or self._last_final())
        # 按第 ch 章所在部的视图回答：问前传时不该答出后传的状态，别部没引入的配角等同于不存在（D43）
        canon = self.studio.canon_for(ch) if ch > 0 else self.studio.canon
        slot = slots.get("slot") if slots.get("slot") in SLOTS else None
        facts = canon.state_after(ch, eid, slot)
        if not facts:
            return {"type": "answer", "text": f"到第 {ch} 章为止，没有记录{canon.label(eid)}的{slot or '状态'}。"}
        lines = [f"第 {ch} 章结束时，{canon.label(eid)}："]
        for f in facts:
            d = canon.delta(f["id"])
            src = f"，出处第{d['ch']}章「{d['quote']}」" if d and d["quote"] else ""
            lines.append(f"- {canon.describe(f)}{src}")
        return {"type": "answer", "text": "\n".join(lines)}

    async def _i_change_setting(self, slots, utterance):
        canon = self.studio.canon
        eid = self._entity(slots)
        slot, ch = slots.get("slot"), int(slots.get("ch") or 0)
        if slot not in SLOTS:
            raise ToolError(f"「{slot}」不是可修改的设定项，可选：{'、'.join(SLOTS)}")
        old = [d for d in canon.live_deltas(ch) if d["ch"] == ch and d["entity"] == eid and d["slot"] == slot
               and d["op"] == "set" and (not slots.get("old_key") or d["key"] == slots["old_key"])]
        if not old:
            raise ToolError(f"第 {ch} 章没有记录{canon.label(eid)}的{slot}，是不是章节号不对？")
        add = [{"ch": ch, "entity": eid, "slot": slot, "op": "set", "key": slots.get("key") or d["key"],
                "value": slots.get("value") or d["value"]} for d in old]
        lines = [f"将作废：#{d['id']} 第{ch}章 {canon.label(eid)}·{slot}[{d['key']}] = {d['value']}（「{d['quote']}」）"
                 for d in old]
        lines += [f"将新增：第{ch}章 {canon.label(eid)}·{slot}[{a['key']}] = {a['value']}（作者裁定）" for a in add]
        lines.append(f"然后对第 {ch} 章起的所有定稿章节做影响分析，列出需要修改的段落，由你逐章决定是否自动修复。")
        return self._propose("change_setting", {"void": [d["id"] for d in old], "add": add, "reason": utterance},
                             "\n".join(lines))

    async def _i_rewrite(self, slots, utterance):
        s = self.studio
        ch = int(slots.get("ch") or 0)
        if ch not in s.chapters.finals():
            raise ToolError(f"第 {ch} 章还没定稿。流程中的章节请在审批时直接修改。")
        have = {p["pid"] for p in s.chapters.paragraphs(s.chapters.current(ch))}
        pids = slots.get("pids") or sorted(have)
        if set(pids) - have:
            raise ToolError(f"第 {ch} 章没有这些段落：{sorted(set(pids) - have)}")
        preview = (f"将按「{slots.get('instruction') or utterance}」重写第 {ch} 章的 {len(pids)} 段，"
                   f"生成新版本并重新抽取，然后对第 {ch + 1} 章起做影响分析。")
        return self._propose("rewrite", {"ch": ch, "pids": pids, "instruction": slots.get("instruction") or utterance},
                             preview)

    async def _i_adjust_outline(self, slots, utterance):
        s = self.studio
        from_ch = int(slots.get("from_ch") or self._last_final() + 1)
        if from_ch <= self._last_final():
            raise ToolError(f"第 {from_ch} 章已经写完了；粗纲只能从第 {self._last_final() + 1} 章起调整。")
        return self._propose("adjust_outline", {"from_ch": from_ch, "instruction": slots.get("instruction") or utterance},
                             f"将由 Architect 按「{slots.get('instruction') or utterance}」重写第 {from_ch}–{s.n} 章的粗纲。")

    async def _i_adjust_style(self, slots, utterance):
        s = self.studio
        next_ch = self._last_final() + 1
        asset_query = (slots.get("asset_name") or "").strip()
        instruction = (slots.get("instruction") or "").strip()
        blend = bool(slots.get("blend", True))
        matched = s.style_lib.find_by_name(asset_query) if asset_query else None

        if asset_query and not matched and not instruction:
            raise ToolError(f"文风资产库中暂未找到名为「{asset_query}」的文风卡，请先在「文风工坊」中蒸馏创建，或直接描述具体的文风修改要求。")

        if matched:
            mode_desc = "融合保留当前人称与既有角色口吻" if (blend and s.plan("style")) else "整卡挂载并适配本书角色口吻"
            extra_desc = f"，并附带微调要求「{instruction}」" if instruction and instruction != asset_query else ""
            preview = (f"将切换挂载全局文风卡「{matched['name']}」（{mode_desc}{extra_desc}），"
                       f"自第 {next_ch} 章及后续规划/写稿起生效。")
            payload = {"asset_id": matched["id"], "blend": blend,
                       "instruction": instruction if instruction != asset_query else ""}
            return self._propose("adjust_style", payload, preview)

        eff_inst = instruction or utterance
        preview = f"将按「{eff_inst}」修订本书文风与角色口吻档案，自第 {next_ch} 章及后续写稿起生效。"
        return self._propose("adjust_style", {"asset_id": None, "blend": False, "instruction": eff_inst}, preview)

    async def _i_control(self, slots, utterance):
        # 暂停/继续不改内容，直接生效；worker 进程在每一步之前检查这个标记
        action = slots.get("action")
        if action in ("auto", "gated"):
            self.studio.set_mode("autopilot" if action == "auto" else "collab", via="router")
            return {"type": "done", "text": ("已切到自动值守：常规审批自动通过，高危问题仍会停下等你。"
                                           if action == "auto" else "已切到人机协作：下一个审批点起停下等你确认。")}
        paused = action == "pause"
        self.studio.db.put("paused", paused)
        return {"type": "done", "text": "已暂停，当前这一步做完后停下。" if paused else "已继续。"}

    def confirm(self, task_id: int):
        self.studio.db.x("UPDATE tasks SET status = 'queued' WHERE id = ? AND status = 'proposed'", task_id)

    def cancel(self, task_id: int):
        self.studio.db.x("UPDATE tasks SET status = 'cancelled' WHERE id = ? AND status = 'proposed'", task_id)

    def queue_sweep(self, from_ch: int, decisions: dict[int, str]) -> int:
        """作者看完影响报告、逐章选好处理方式后调用：选择本身就是确认，直接进队列。"""
        db = self.studio.db
        return db.x("INSERT INTO tasks(kind, payload, preview, status, created_at) VALUES (?,?,?,?,?)", "impact_sweep",
                    json.dumps({"from_ch": from_ch, "decisions": decisions}), "按作者的逐章选择修复", "queued",
                    db.clock()).lastrowid


INTENTS = ("query", "change_setting", "rewrite", "adjust_outline", "adjust_style", "control")


async def execute(studio, kind: str, payload: dict):
    """worker 进程执行已确认的任务。"""
    if kind == "adjust_style":
        profile = None
        if payload.get("asset_id"):
            profile = await mount_style_asset(studio, payload["asset_id"], blend=bool(payload.get("blend", True)))
        if (payload.get("instruction") or "").strip():
            profile = await revise_style(studio, payload["instruction"])
        return {"style_name": (profile or {}).get("asset_name") or "已修订文风档案"}
    if kind == "change_setting":
        return await change_setting(studio, payload)
    if kind == "impact_sweep":
        return await sweep(studio, payload["from_ch"], {int(k): v for k, v in payload["decisions"].items()})
    if kind == "rewrite":
        ch = payload["ch"]
        vid = studio.chapters.current(ch)
        issue = {"message": payload["instruction"], "proposal": payload["instruction"], "pids": payload["pids"],
                 "fact_ids": []}
        out = await run_worker(studio, PATCH, patch_task(studio, ch, vid, [issue]), task_id=f"rewrite-ch{ch}-v{vid}")
        new = studio.chapters.patch(vid, {p["pid"]: p["text"] for p in out["patches"]}, actor="writer", reason="rewrite")
        await studio.refinalize(ch, new)
        return {"version": new, "impact": await scan(studio, ch + 1)}
    if kind == "adjust_outline":
        outline = studio.plan("outline")
        task = {"bible": studio.plan("bible"), "n_chapters": studio.n, "from_ch": payload["from_ch"],
                "instruction": payload["instruction"], "current_outline": outline["chapters"],
                "written": [r["summary"] for r in studio.db.q("SELECT summary FROM chapters WHERE final = 1 ORDER BY ch")]}
        out = await run_worker(studio, OUTLINE, task, task_id=f"outline-from{payload['from_ch']}")
        keep = [c for c in outline["chapters"] if c["ch"] < payload["from_ch"]]
        studio._save_plan("outline", 0, {"chapters": keep + sorted(out["chapters"], key=lambda c: c["ch"])}, approved=1)
        return {"from_ch": payload["from_ch"]}
    raise ValueError(f"未知任务类型 {kind}")