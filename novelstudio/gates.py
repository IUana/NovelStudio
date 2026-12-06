"""审批点与写作模式（D30–D35）。

每个 AWAIT_* 状态都是一个审批点（gate）。能不能离开由一张策略表决定：gate → manual | auto
（AWAIT_HUMAN 多一档 always）。写作模式只是策略表的预设，所以「随时切换」= 改一行 kv：
状态机每次判断都现读，切换在下一个审批点生效，正在执行的步骤不受影响（D32）。

为什么把每章的审批点放进后端：以前「批准细纲」「回灌勾选」只是前端单步推进模拟出来的，
CLI 根本没有人机协作模式；现在 CLI、API、前端共用这一套语义（D30）。
"""

GATE_OF = {"AWAIT_BIBLE": "bible", "AWAIT_OUTLINE": "outline", "AWAIT_ONBOARD": "onboard",
           "AWAIT_PLAN": "plan", "AWAIT_CANON": "canon", "AWAIT_HUMAN": "human"}
GATES = tuple(GATE_OF.values())

PRESETS = {
    # 人机协作：每个审批点都等作者
    "collab": {g: "manual" for g in GATES},
    # 自动值守：常规审批点自动放行；AWAIT_HUMAN 按 D33 分情况（见 HUMAN_AUTO_OK）
    "autopilot": {g: "auto" for g in GATES},
    # 批处理（CLI --auto、评测、100 章压测）：连 AWAIT_HUMAN 也一律接受。不在 UI 上出现
    "batch": {**{g: "auto" for g in GATES}, "human": "always"},
    # 兼容：从没选过模式的项目（CLI 新建、老工程）= 基线 D4（设定集、粗纲人审，章节自动跑，高危停机）。
    # 界面上新建 / 导入的工程建库时就写入 collab（api.new_project_mode）
    "classic": {"bible": "manual", "outline": "manual", "onboard": "manual",
                "plan": "auto", "canon": "auto", "human": "manual"},
}
UI_PRESETS = ("collab", "autopilot")

# 自动值守下 AWAIT_HUMAN 可以「带着问题定稿」的原因。Editor 判 human 的（剧情二选一、要改设定）不在这里：
# 错误的剧情选择一旦进了 canon，后面每一章都建立在它上面（D33）
HUMAN_AUTO_OK = {"rounds_exhausted", "not_decreasing"}
HUMAN_REASONS = ("editor_human", "rounds_exhausted", "not_decreasing", "unresolved_human")

# 事后补审（D34）：作者看过自动放行的章节后留一条 gate='review' 的人工记录。
# 它不是状态机的审批点（不进 GATES / 策略表），只用来把这一章从「自动定稿」名单里摘掉
REVIEW = "review"

# 回灌取消勾选 = 抽取误报（D35）。extract_error 进抽取 P/R 的人工标注；unimportant 只是不入库
REJECT_REASONS = ("extract_error", "unimportant")


def policy(db, ctor_auto: bool = False) -> dict:
    """当前生效的策略：{"preset", "gates"}。优先级：显式策略 > 旧版 gate_mode 开关 > 构造参数。"""
    p = db.get("gate_policy")
    if p:
        return {"preset": p.get("preset", "custom"), "gates": {**PRESETS["collab"], **p.get("gates", {})}}
    gm = db.get("gate_mode")   # 旧前端写的二值开关；兼容读取
    if gm in ("auto", "gated"):
        name = "autopilot" if gm == "auto" else "collab"
    else:
        name = "batch" if ctor_auto else "classic"
    return {"preset": name, "gates": dict(PRESETS[name])}


def set_preset(db, name: str) -> None:
    if name not in PRESETS:
        raise ValueError(f"未知的写作模式：{name}（可选 {', '.join(PRESETS)}）")
    with db.tx():
        db.put("gate_policy", {"preset": name, "gates": dict(PRESETS[name])})
        db.x("DELETE FROM kv WHERE key = 'gate_mode'")   # 以新策略为准，旧开关作废


def set_gate(db, gate: str, value: str, ctor_auto: bool = False) -> None:
    """单独改某个审批点（自定义模式，如「只管细纲」）。预设名变成 custom，状态机不用改。"""
    if gate not in GATES:
        raise ValueError(f"未知的审批点：{gate}")
    allowed = ("manual", "auto", "always") if gate == "human" else ("manual", "auto")
    if value not in allowed:
        raise ValueError(f"{gate} 只能设为 {allowed}")
    cur = policy(db, ctor_auto)["gates"]
    with db.tx():
        db.put("gate_policy", {"preset": "custom", "gates": {**cur, gate: value}})
        db.x("DELETE FROM kv WHERE key = 'gate_mode'")


def record(db, gate: str, m, by: str, preset: str, note: str | None = None) -> None:
    """放行留痕（D34）。在状态转移的同一个事务里调用，崩溃重跑也只会留下一条。"""
    db.x("DELETE FROM approvals WHERE gate = ? AND ch IS ? AND version IS ?", gate, m["ch"], m["version"])
    db.x("INSERT INTO approvals(gate, ch, version, by, preset, note, ts) VALUES (?,?,?,?,?,?,?)",
         gate, m["ch"], m["version"], by, preset, note, db.clock())


def auto_gates(db, ch: int, version) -> list[str]:
    """这一章当前版本有哪些审批点是自动放行、且还没人补审过的（目录里标「自动定稿」、补审入口用）。
    按记录先后比较而不是按版本：细纲的放行记录没有版本号，补审之后改稿出了新版本也不该让它重新冒出来；
    补审之后再被自动放行的（例如影响修复重新定稿）才重新算。"""
    last = db.one("SELECT MAX(id) AS id FROM approvals WHERE ch = ? AND gate = ?", ch, REVIEW)["id"] or 0
    return [r["gate"] for r in db.q("SELECT gate FROM approvals WHERE ch = ? AND by = 'auto' AND id > ? AND "
                                    "(version IS NULL OR version = ?) AND gate IN ('plan', 'human', 'canon') "
                                    "ORDER BY id", ch, last, version)]
