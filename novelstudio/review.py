"""等待态审阅报告与自然语言交互向导（所有 AWAIT_* 审批点统一走 review 入口：
设定集 / 粗纲 / 续写接管 / 本章细纲 / 回灌核准 / 章节问题）。"""
import json
from pathlib import Path

from .editor import describe_canon_op, extract_mentioned_pids, repropose_issue
from .machine import BLOCKING, FIXABLE

SEV_ORDER = {"high": 0, "medium": 1, "low": 2}
MODE_LABEL = {"patch": "局部段落修改", "rewrite": "整章重写", "none": "正文保留不改"}


def _cmd_review(studio) -> str:
    return f'python -m novelstudio --home "{studio.home}" review'


def _effective_mode_and_pids(studio, i) -> tuple[str, list[str], list[dict]]:
    ops = json.loads(i["canon_ops"] or "[]")
    valid_pids = {p["pid"] for p in studio.chapters.paragraphs(i["version"])}
    pids = json.loads(i["pids"] or "[]")
    mode = i["edit_mode"] or (i["action"] if i["action"] in FIXABLE else ("none" if ops else ""))
    if mode == "patch":
        pids = list(dict.fromkeys([*pids, *extract_mentioned_pids(i["proposal"] or "", valid_pids)]))
    return mode, pids, ops


def _render_bible(studio) -> list[str]:
    b = studio.plan("bible")
    if not b:
        return ["（尚未生成设定集）"]
    realms_txt = " < ".join(b.get("realms", [])) or "（无等级体系）"
    lines = [f"## 设定集审阅：《{b.get('title', '未命名')}》", "", f"**核心前提**：{b.get('premise', '')}", "",
             f"**境界/等级体系**（低 → 高）：{realms_txt}"]
    if b.get("rules"):
        lines += ["", "### 世界规则"] + [f"- **{r['key']}**（{r['kind']}）：{r['value']}" for r in b["rules"]]
    lines += ["", "### 登场实体"]
    for e in b.get("entities", []):
        alias = f"（别名：{'、'.join(e['aliases'])}）" if e.get("aliases") else ""
        lines.append(f"- `{e['id']}` [{e['kind']} / {e.get('tier', 'main')}] **{e['name']}**{alias}")
    lines += ["", "### 开篇初始状态（第 0 章）"]
    for s in b.get("initial", []):
        slot = f"{s['slot']}[{s['key']}]" if s.get("key") else s["slot"]
        lines.append(f"- `{s['entity']}` · {slot} = {s['value']}")
    lines += ["", "### 伏笔规划"]
    for t in b.get("threads", []):
        lines.append(f"- `{t['id']}` **{t['title']}**（计划第 {t['plant_ch']} 章埋设 → 第 {t['payoff_ch']} 章回收）")
    lines += ["", "## 如何审阅", "在终端运行以下命令，可一键批准通过，或直接输入自然语言修改意见让 Architect 重新生成设定集：",
              "```powershell", _cmd_review(studio), "```"]
    return lines


def _render_outline(studio) -> list[str]:
    out = studio.plan("outline")
    if not out:
        return ["（尚未生成粗纲）"]
    b = studio.plan("bible") or {}
    first, last = studio.book_range()
    if first > 1:   # 系列里新开的一部：只审这一部的粗纲，外加分卷、引入名单和本部线索（D37、D41、D42）
        from . import hierarchy as h
        bid = h.active_book(studio.db)
        bo = studio.plan(f"book_outline:{bid}") or {}
        book = h.book(studio.db, bid)
        lines = [f"## 《{book['title'] or bid}》粗纲审阅（第 {first}–{last} 章，{book['continuity_mode']}）", ""]
        for c in bo.get("chapters", []):
            lines.append(f"- **第 {c['ch']} 章**" + (f"《{c['title']}》" if c.get("title") else "") + f"：{c['summary']}")
        if bo.get("volumes"):
            lines += ["", "### 分卷"] + [f"- {v.get('title') or '（无题）'}：第 {v['from_ch']}–{v['to_ch']} 章"
                                         for v in bo["volumes"]]
        names = {r["id"]: r["name"] for r in studio.db.q("SELECT id, name FROM entities")}
        lines += ["", "### 引入的别部配角（cast_import）"]
        lines += [f"- `{e}` {names.get(e, '?')}" for e in bo.get("cast_import") or []] or ["- （无）"]
        lines += ["", "### 本部登记的线索"]
        lines += [f"- `{t['id']}` {t['title']}：埋第 {t['plant_ch']} 章 / "
                  + (f"回收第 {t['payoff_ch']} 章" if t.get("payoff_ch") else "跨部回收")
                  + f"（{t.get('scope', 'book')}）" for t in bo.get("threads") or []] or ["- （无）"]
        lines += ["", "## 如何审阅", "```powershell", _cmd_review(studio), "```"]
        return lines
    lines = [f"## 全书粗纲审阅（共 {len(out.get('chapters', []))} 章）", ""]
    for c in out.get("chapters", []):
        act = f"〔{c['act']}〕" if c.get("act") else ""
        title = f"《{c['title']}》" if c.get("title") else ""
        lines.append(f"- **第 {c['ch']} 章**{act}{title}：{c['summary']}")
    if b.get("threads"):
        lines += ["", "### 伏笔节点对照"]
        for t in b["threads"]:
            lines.append(f"- `{t['id']}` {t['title']}：埋设第 {t['plant_ch']} 章 / 回收第 {t['payoff_ch']} 章")
    lines += ["", "## 如何审阅", "在终端运行以下命令，可一键批准通过，或直接输入自然语言修改意见让 Architect 调整粗纲：",
              "```powershell", _cmd_review(studio), "```"]
    return lines


def _fact_detail(studio, fid: int, ch: int) -> str:
    f = studio.canon.fact(fid)
    if not f:
        return f"- `#{fid}` （事实不存在或已更新移除）"
    d = studio.canon.delta(fid)
    src = (f"来源：第 {d['ch']} 章 `{d['pid'] or d['source']}`「{d['quote']}」"
           if d and d["quote"] else f"来源：{d['source'] if d else '?'}")
    return f"- `#{fid}` {studio.canon.describe(f, ch)}（{src}）"


def _excerpt(studio, vid: int, pids: list[str], quote: str | None) -> list[str]:
    paras = studio.chapters.paragraphs(vid)
    if not pids:
        return [f"> 引句：「{quote}」"] if quote else ["（无定位段落，属整章或节拍级问题）"]
    order = [p["pid"] for p in paras]
    by_pid = {p["pid"]: p for p in paras}
    show = set(pids)
    for pid in pids:
        if pid in order:
            idx = order.index(pid)
            for j in (idx - 1, idx + 1):
                if 0 <= j < len(order):
                    show.add(order[j])
    out = []
    for pid in order:
        if pid in show:
            mark = "👉" if pid in pids else "  "
            p = by_pid[pid]
            out.append(f"> {mark} **[{pid}]**（场景 `{p['scene']}`）{p['text']}")
    return out


def _sorted_open_blocking(studio, vid: int) -> list:
    rows = studio.db.q("SELECT * FROM issues WHERE version = ? AND status = 'open' AND action IN ('human','rewrite','patch')", vid)
    return sorted(rows, key=lambda x: (SEV_ORDER.get(x["severity"], 9), x["id"]))


def _render_human(studio, m) -> list[str]:
    ch, vid, rnd = m["ch"], m["version"], m["round"]
    db, chapters = studio.db, studio.chapters
    ver = chapters.version(vid)
    parent = ver["parent"] if ver else None
    lines = [f"## 第 {ch} 章人工审阅（版本 v{vid}，已自动修订 {rnd} 轮）", ""]
    if m["note"]:
        lines += [f"> **停机原因**：{m['note']}", ""]

    if parent:
        prev_issues = db.q("SELECT * FROM issues WHERE version = ? AND status IN ('fixed', 'unresolved') ORDER BY id", parent)
        diffs = [d for d in chapters.diff(parent, vid) if d["op"] != "same"]
        lines.append(f"### 一、上轮修订轨迹（v{parent} → v{vid}，变更 {len(diffs)} 段）")
        for p in prev_issues:
            tag = "✅ 已修好" if p["status"] == "fixed" else "⚠️ 仍未消解"
            lines.append(f"- {tag} `#{p['id']}` [{p['kind']}/{p['severity']}]：{p['message'].splitlines()[0][:100]}")
        for d in diffs:
            lines.append(f"- **`[{d['pid']}]` ({d['op']})**")
            if d["old"]:
                lines.append(f"  - 旧：{d['old']}")
            if d["new"]:
                lines.append(f"  - 新：{d['new']}")
        lines.append("")

    open_blk = _sorted_open_blocking(studio, vid)
    all_issues = db.q("SELECT * FROM issues WHERE version = ? ORDER BY id", vid)
    others = [i for i in all_issues if i["status"] == "dropped" or i["action"] == "none"]

    lines.append(f"### 二、待处理问题（共 {len(open_blk)} 条，按严重度排序）")
    if not open_blk:
        lines.append("当前版本已无未处理的阻塞问题。")
    for idx, i in enumerate(open_blk, 1):
        mode, pids, ops = _effective_mode_and_pids(studio, i)
        mode_tag = MODE_LABEL.get(mode, "待整理结构化方案")
        fids = json.loads(i["fact_ids"])
        lines += [
            "",
            f"#### [{idx}/{len(open_blk)}] Issue #{i['id']} · 严重度 `{i['severity']}` | 类型 `{i['kind']}` | 默认动作：`{mode_tag}`",
            f"- **涉及段落**：{', '.join(f'`{p}`' for p in pids) or '（不涉及特定段落）'}",
            f"- **编辑诊断**：\n  {i['message']}",
            f"- **当前默认方案（选 `1` 执行）**：\n  {i['proposal'] or '（无）'}",
        ]
        if ops:
            lines.append("- **关联设定变更（选 `1` 时自动写入 Canon）**：")
            lines += [f"  - {describe_canon_op(studio, op)}" for op in ops]
        if i["alt"]:
            lines.append(f"- **备选方向（想选它可在审阅时输入“选备选”或你的想法）**：\n  {i['alt']}")
        if fids:
            lines.append("- **关联 Canon 事实**：")
            lines += ["  " + _fact_detail(studio, fid, ch) for fid in fids]
        lines.append("- **草稿原文片段（👉 为涉及段落，前后各附一段语境）**：")
        lines += _excerpt(studio, vid, json.loads(i["pids"]) or pids[:3], i["quote"])

    if others:
        lines += ["", f"### 三、已自动筛除误报与非阻塞提示（{len(others)} 条）"]
        for i in others:
            tag = "已筛除误报" if i["status"] == "dropped" else f"提示({i['kind']})"
            lines.append(f"- `#{i['id']}` [{tag}]：{i['message'].splitlines()[0][:100]}")

    lines += ["", "## 如何审阅",
              "在终端运行以下命令进入交互向导（逐条选择 `1 同意当前方案 / 2 提意见重出方案 / 3 忽略本条 / 4 忽略所有剩余问题`）：",
              "```powershell", _cmd_review(studio), "```"]
    return lines


def _render_onboard(studio) -> list[str]:
    onboard = studio.db.get("onboard") or {}
    K = int(onboard.get("written_ch") or 0)
    start_ch = int(onboard.get("start_ch") or (K + 1 if K > 0 else 1))
    b = studio.plan("bible") or {}
    style = studio.plan("style")
    out = studio.plan("outline") or {}
    canon = studio.canon

    mode_map = {"manuscript": "残稿续写", "outline": "按提纲重构思开书", "manuscript+outline": "残稿 + 原提纲融合续写"}
    lines = [
        f"## 续写/重构思接管审阅：《{b.get('title', '未命名')}》",
        f"- **接管模式**：{mode_map.get(onboard.get('mode', ''), '导入接管')}  |  "
        f"**已定稿原稿**：{f'第 1–{K} 章' if K > 0 else '无（从第 1 章新开书）'}  |  "
        f"**即将执笔区间**：第 `{start_ch}`–`{studio.n}` 章",
        "",
        "### 一、设定集与当前接管状态",
        f"- **核心前提**：{b.get('premise', '')}",
        f"- **境界/等级体系**：{' < '.join(b.get('realms', [])) or '（无等级体系）'}",
    ]
    if b.get("rules"):
        for r in b["rules"]:
            lines.append(f"- **世界规则 · {r['key']}**：{r['value']}")
    lines.append("- **核心实体**：" + ("、".join(f"{e['name']}(`{e['id']}`)" for e in b.get("entities", [])[:15]) or "（无）"))
    if K > 0:
        mains = [e["id"] for e in studio.db.q("SELECT id FROM entities WHERE tier = 'main' ORDER BY kind, id")]
        facts = [canon.describe(f, K + 1) for eid in mains for f in canon.state_after(K, eid)]
        lines.append(f"- **第 {K} 章末角色/世界生效状态**：")
        lines += ([f"  - {txt}" for txt in facts] or ["  - （暂无显式状态增量）"])
        open_th = [s for s in canon.thread_status(K).values() if s["resolved"] is None]
        lines.append("- **待续写推进/回收的伏笔线索**：")
        lines += ([f"  - `{s['id']}` **{s['title']}**（已埋设章：{s['planted'] or '待埋'} → 计划第 {s['payoff_ch']} 章回收）"
                   for s in open_th] or ["  - （无未结伏笔）"])
        arcs = studio.db.q("SELECT start_ch, end_ch, summary FROM arcs ORDER BY start_ch")
        if arcs:
            lines.append("- **远期卷宗浓缩摘要**：")
            lines += [f"  - 第 {r['start_ch']}–{r['end_ch']} 章：{r['summary']}" for r in arcs]
    else:
        for t in b.get("threads", []):
            lines.append(f"- **伏笔 `{t['id']}`**：{t['title']}（第 {t['plant_ch']} 章埋 → 第 {t['payoff_ch']} 章收）")

    lines += ["", "### 二、文风与角色口吻档案"]
    if style:
        sm = style.get("metrics") or {}
        pov_txt = "第一人称「我」主视角" if sm.get("pov") == "first" else "第三人称视角"
        lines += [
            f"- **统计指标**：{pov_txt} | 引号 `{sm.get('quote_style', '“”')}` | "
            f"均段长 `{sm.get('avg_para_chars', 0)}` 字 | 短段占比 `{int(sm.get('short_para_ratio', 0) * 100)}%` | "
            f"对话段占比 `{int(sm.get('dialogue_ratio', 0) * 100)}%`",
            f"- **叙述腔调**：{style.get('narrative_voice', '')}",
            f"- **行文节奏**：{style.get('pacing_habit', '')}",
        ]
        if style.get("banned_words"):
            lines.append(f"- **禁用违和词**：{'、'.join(f'`{w}`' for w in style['banned_words'])}")
        if style.get("character_voices"):
            lines.append("- **角色口吻卡**：")
            for v in style["character_voices"]:
                lines.append(f"  - **{canon.label(v['entity'])}**（`{v['entity']}`）：{v['voice']}")
        if style.get("exemplars"):
            lines.append("- **精选原稿文风范例**：")
            for ex in style["exemplars"][:3]:
                lines.append(f"  > 【{ex['kind']}·第{ex['ch']}章】{ex['text'][:180]}")
    else:
        lines.append("（当前为纯提纲开书模式，未导入原稿；如需指定第一/第三人称或文风偏好，可在审阅时直接输入意见生成）")

    future_chs = [c for c in out.get("chapters", []) if c["ch"] >= start_ch]
    lines += ["", f"### 三、后续章节粗纲（第 {start_ch}–{studio.n} 章，共 {len(future_chs)} 章）"]
    if K > 0:
        rec = studio.db.q("SELECT ch, summary FROM chapters WHERE final = 1 AND ch <= ? ORDER BY ch DESC LIMIT 2", K)
        for r in reversed(rec):
            lines.append(f"- *（前文衔接 · 第 {r['ch']} 章原稿）*：{r['summary']}")
    for c in future_chs:
        act = f"〔{c['act']}〕" if c.get("act") else ""
        title = f"《{c['title']}》" if c.get("title") else ""
        lines.append(f"- **第 {c['ch']} 章**{act}{title}：{c['summary']}")

    lines += [
        "",
        "## 如何审阅",
        "在终端运行以下命令：按 `1` 确认接管并开始写作；或直接输入自然语言修改意见（如调整角色口吻、修改人称视角、补充设定或改动后续粗纲走向）：",
        "```powershell",
        _cmd_review(studio),
        "```",
    ]
    return lines


def _delta_line(studio, d) -> str:
    e = studio.canon.entity_any(d["entity"])
    name = e["name"] if e else d["entity"]
    slot = d["slot"] + (f"[{d['key']}]" if d["key"] else "")
    val = f" → {d['value']}" if d["value"] not in (None, "") else ""
    tag = f"（已取消：{d['reject_reason']}）" if d["void"] else ""
    return f"#{d['id']} {name}·{slot} {d['op']}{val}{tag}" + (f"　「{d['quote'][:40]}」" if d["quote"] else "")


def _render_plan(studio, m) -> list[str]:
    plan = studio.plan("ch_plan", m["ch"]) or {}
    lines = [f"## 第 {m['ch']} 章细纲（待批准）", f"- **故事日**：{plan.get('story_day', '-')}", "", "### 场景"]
    for sc in plan.get("scenes", []):
        lines.append(f"- `{sc['id']}` @ {sc.get('location', '')}：{'、'.join(sc.get('characters', []))}")
    lines += ["", "### 节拍"]
    for b in plan.get("beats", []):
        th = f"（线索：{'、'.join(b['threads'])}）" if b.get("threads") else ""
        lines.append(f"- `{b['id']}`[{b.get('scene', '')}] {b['text']}{th}")
    lines += ["", "## 如何审阅", "按 `1` 批准并开始写正文，按 `2` 让 Architect 重新生成：", "```powershell",
              _cmd_review(studio), "```"]
    return lines


def _render_canon(studio, m) -> list[str]:
    row = studio.db.one("SELECT summary FROM chapters WHERE ch = ?", m["ch"])
    lines = [f"## 第 {m['ch']} 章回灌核准", f"- **本章摘要**：{row['summary'] if row else ''}", "",
             "### 抽取到的设定增量（默认全部入库）"]
    lines += [f"- {_delta_line(studio, d)}" for d in studio.pending_canon()]
    lines += ["", "取消勾选 = 判为抽取误报，必须选理由：`extract_error`（抽错了）/ `unimportant`（不值得入库）。",
              "如果是不想要这段剧情，请去改正文，而不是在这里取消。", "```powershell", _cmd_review(studio), "```"]
    return lines


def render_review(studio) -> str:
    m = studio.machine()
    head = [
        "# AI Novel Studio · 审阅单",
        f"- **状态**：`{m['state']}`  |  **章节**：第 `{m['ch']}` / `{studio.n}` 章  |  "
        f"**版本**：`{m['version'] if m['version'] is not None else '-'}`  |  **轮次**：`{m['round']}`  |  "
        f"**累计消耗**：`{studio.llm.spent():,}` 字符",
        "",
    ]
    if m["state"] == "AWAIT_BIBLE":
        body = _render_bible(studio)
    elif m["state"] == "AWAIT_OUTLINE":
        body = _render_outline(studio)
    elif m["state"] == "AWAIT_ONBOARD":
        body = _render_onboard(studio)
    elif m["state"] == "AWAIT_PLAN":
        body = _render_plan(studio, m)
    elif m["state"] == "AWAIT_CANON":
        body = _render_canon(studio, m)
    elif m["state"] == "AWAIT_HUMAN" and m["version"]:
        body = _render_human(studio, m)
    else:
        finals = studio.chapters.finals()
        body = [f"当前不在人工等待点（状态 `{m['state']}`，已定稿章节：{finals or '无'}）。"]
    return "\n".join(head + body) + "\n"


def write_review(studio) -> Path:
    path = studio.home / "review.md"
    path.write_text(render_review(studio), encoding="utf-8")
    return path


def brief_waiting(studio, review_path: Path | None = None) -> str:
    """worker 停机时打印在终端的精简提示。"""
    m = studio.machine()
    path = review_path or (studio.home / "review.md")
    lines = [f"\n=== 等待人工审阅：{m['state']}（第 {m['ch']} 章" + (f" · v{m['version']}" if m["version"] else "") + "）==="]
    if m["note"]:
        lines.append(f"原因：{m['note']}")
    if m["state"] == "AWAIT_BIBLE":
        b = studio.plan("bible") or {}
        lines.append(f"设定集：《{b.get('title', '')}》 | 实体 {len(b.get('entities', []))} 个 | "
                     f"境界 {' < '.join(b.get('realms', []))} | 伏笔 {len(b.get('threads', []))} 条")
    elif m["state"] == "AWAIT_OUTLINE":
        out = studio.plan("outline") or {}
        chs = out.get("chapters", [])
        lines.append(f"粗纲：共 {len(chs)} 章" + (f"（第1章：{chs[0]['summary'][:40]}…）" if chs else ""))
    elif m["state"] == "AWAIT_ONBOARD":
        onboard = studio.db.get("onboard") or {}
        b = studio.plan("bible") or {}
        st = studio.plan("style") or {}
        pov = "第一人称" if (st.get("metrics") or {}).get("pov") == "first" else ("第三人称" if st else "默认视角")
        K = int(onboard.get("written_ch") or 0)
        start_ch = int(onboard.get("start_ch") or (K + 1 if K > 0 else 1))
        lines.append(f"作品：《{b.get('title', '')}》 | 已导入 {K} 章 | 续写第 {start_ch}–{studio.n} 章 | "
                     f"实体 {len(b.get('entities', []))} 个 | 文风：{pov}（口吻卡 {len(st.get('character_voices', []))} 张）")
    elif m["state"] == "AWAIT_PLAN":
        plan = studio.plan("ch_plan", m["ch"]) or {}
        lines.append(f"细纲：{len(plan.get('scenes', []))} 个场景 · {len(plan.get('beats', []))} 个节拍")
    elif m["state"] == "AWAIT_CANON":
        lines.append(f"待核准设定增量：{len(studio.pending_canon())} 条")
    elif m["state"] == "AWAIT_HUMAN" and m["version"]:
        open_blk = _sorted_open_blocking(studio, m["version"])
        for idx, i in enumerate(open_blk, 1):
            mode, pids, _ = _effective_mode_and_pids(studio, i)
            loc = ",".join(pids[:3]) + ("…" if len(pids) > 3 else "") if pids else "不改段"
            head = i["message"].replace("\n", " ")[:68]
            lines.append(f"  [{idx}/{len(open_blk)}] #{i['id']} [{i['severity']}/{i['kind']}] ({loc}) {head}")
    lines.append(f"完整审阅单：{path}")
    lines.append(f"进入交互审阅：{_cmd_review(studio)}")
    return "\n".join(lines)


def _format_card(studio, i, idx: int, total: int) -> str:
    ch, vid = i["ch"], i["version"]
    mode, pids, ops = _effective_mode_and_pids(studio, i)
    mode_tag = MODE_LABEL.get(mode, "待整理为结构化方案")
    lines = [
        "",
        "─" * 68,
        f"【问题 {idx}/{total}】Issue #{i['id']}  |  严重度：{i['severity']}  |  类型：{i['kind']}",
        "─" * 68,
        f"■ 编辑诊断：\n  {i['message']}",
    ]
    fids = json.loads(i["fact_ids"])
    if fids:
        lines.append("■ 关联设定事实：")
        for fid in fids:
            f = studio.canon.fact(fid)
            if f:
                lines.append(f"  - #{fid} {studio.canon.describe(f, ch)}")
    raw_pids = json.loads(i["pids"]) or pids[:2]
    if raw_pids:
        lines.append("■ 涉及原文段落：")
        by_pid = {p["pid"]: p["text"] for p in studio.chapters.paragraphs(vid)}
        for pid in raw_pids[:3]:
            if pid in by_pid:
                lines.append(f"  [{pid}] {by_pid[pid]}")
    lines.append(f"\n▶ 当前默认方案（{mode_tag}" + (f" · 目标段落 {', '.join(pids)}" if mode == "patch" and pids else "") + "）：")
    lines.append(f"  {i['proposal'] or '（无）'}")
    if ops:
        lines.append("  [将同步写入 Canon 的设定变更]：")
        for op in ops:
            lines.append(f"    • {describe_canon_op(studio, op)}")
    if i["alt"]:
        lines.append(f"\n◇ 备选方向（想改用它可直接输入“选备选”或你的想法）：\n  {i['alt']}")
    return "\n".join(lines)


async def _ask_plan_approval(studio, kind: str, label: str, revise_fn, *, input_fn, output_fn) -> str | None:
    while True:
        path = write_review(studio)
        output_fn(brief_waiting(studio, path))
        output_fn(f"\n请选择：\n  [1] 批准{label}，继续下一步\n"
                  f"  [2] 提出修改意见，让 Architect 重新生成{label}（也可直接输入修改意见文字）\n"
                  f"  [q] 暂不决定，退出审阅")
        ans = (input_fn("> ") or "").strip()
        if ans.lower() in ("q", "quit", "exit"):
            output_fn("已退出审阅（进度保持不变）。")
            return None
        if ans == "1":
            studio.approve(kind)
            output_fn(f"✅ 已批准{label}，后台 worker 将自动继续执行。")
            return "approved"
        feedback = (input_fn(f"请输入你对{label}的修改意见：\n> ") if ans == "2" else ans).strip()
        if not feedback:
            continue
        output_fn(f"正在结合你的意见重新生成{label}，请稍候……")
        await revise_fn(feedback)
        output_fn(f"✨ 新一版{label}已生成并刷新至 {path}。")


async def _ask_onboard_approval(studio, *, input_fn, output_fn) -> str | None:
    label_map = {"bible": "设定集与伏笔", "style": "文风与角色口吻档案", "outline": "后续章节粗纲"}
    while True:
        path = write_review(studio)
        onboard = studio.db.get("onboard") or {}
        start_ch = int(onboard.get("start_ch") or 1)
        output_fn(brief_waiting(studio, path))
        output_fn(
            f"\n请选择：\n"
            f"  [1] 确认接管报告，从第 {start_ch} 章开始正式写作\n"
            f"  [2] 提出修改意见（可改设定集、文风/角色口吻或后续粗纲，也可直接输入自然语言意见）\n"
            f"  [q] 暂不决定，退出审阅"
        )
        ans = (input_fn("> ") or "").strip()
        if ans.lower() in ("q", "quit", "exit"):
            output_fn("已退出审阅（进度保持不变）。")
            return None
        if ans == "1":
            studio.approve("onboard")
            output_fn(f"✅ 已确认接管！运行 worker 将直接从第 {start_ch} 章开始续写/创作。")
            return "approved"
        feedback = (input_fn("请输入你对设定集、文风口吻或后续粗纲的修改意见：\n> ") if ans == "2" else ans).strip()
        if not feedback:
            continue
        output_fn("正在结合你的意见定向修订接管方案，请稍候……")
        targets = await studio.revise_onboard(feedback)
        changed = "、".join(label_map.get(t, t) for t in targets)
        path = write_review(studio)
        output_fn(f"✨ 已同步更新【{changed}】，最新完整报告已写入 {path}。")


async def _ask_ch_plan(studio, *, input_fn, output_fn) -> str | None:
    while True:
        output_fn(brief_waiting(studio, write_review(studio)))
        output_fn("\n请选择：\n  [1] 批准细纲，开始写正文\n  [2] 重新生成细纲\n  [q] 暂不决定，退出审阅")
        ans = (input_fn("> ") or "").strip().lower()
        if ans in ("q", "quit", "exit"):
            output_fn("已退出审阅（进度保持不变）。")
            return None
        if ans == "1":
            studio.approve("plan")
            output_fn("✅ 已批准细纲，后台 worker 将开始写正文。")
            return "approved"
        if ans == "2":
            studio.replan()
            output_fn("已退回 CH_PLAN，worker 下一步会重新生成细纲。")
            return "replan"


async def _ask_canon(studio, *, input_fn, output_fn) -> str | None:
    """回灌核准：输入要取消的增量编号，再选一个理由（同一批共用）。直接回车 = 全部通过。"""
    output_fn(brief_waiting(studio, write_review(studio)))
    for d in studio.pending_canon():
        output_fn("  " + _delta_line(studio, d))
    ans = (input_fn("\n输入要取消入库的增量编号（空格分隔），直接回车 = 全部通过，q 退出：\n> ") or "").strip()
    if ans.lower() in ("q", "quit", "exit"):
        output_fn("已退出审阅（进度保持不变）。")
        return None
    ids = [int(x.lstrip("#")) for x in ans.replace(",", " ").split() if x.lstrip("#").isdigit()]
    reason = None
    while ids and reason is None:
        r = (input_fn("理由：[e] 抽取错误（原文不是这个意思）  [u] 不重要，不值得入库\n> ") or "").strip().lower()
        reason = {"e": "extract_error", "u": "unimportant"}.get(r)
    studio.commit_canon([{"delta_id": i, "reason": reason} for i in ids])
    output_fn(f"✅ 已核准回灌" + (f"，取消 {len(ids)} 条（{reason}）" if ids else "") + "。")
    return "committed"


async def interactive_review(studio, *, input_fn=input, output_fn=print) -> str | None:
    """统一的终端自然语言审阅交互循环。"""
    m = studio.machine()
    state = m["state"]
    if state == "AWAIT_BIBLE":
        return await _ask_plan_approval(studio, "bible", "设定集", studio.revise_bible,
                                        input_fn=input_fn, output_fn=output_fn)
    if state == "AWAIT_OUTLINE":
        return await _ask_plan_approval(studio, "outline", "粗纲", studio.revise_outline,
                                        input_fn=input_fn, output_fn=output_fn)
    if state == "AWAIT_ONBOARD":
        return await _ask_onboard_approval(studio, input_fn=input_fn, output_fn=output_fn)
    if state == "AWAIT_PLAN":
        return await _ask_ch_plan(studio, input_fn=input_fn, output_fn=output_fn)
    if state == "AWAIT_CANON":
        return await _ask_canon(studio, input_fn=input_fn, output_fn=output_fn)
    if state != "AWAIT_HUMAN" or not m["version"]:
        path = write_review(studio)
        output_fn(f"当前状态为 {state}（第 {m['ch']} 章），无需人工审阅。完整状态见：{path}")
        return None

    path = write_review(studio)
    ch, vid = m["ch"], m["version"]
    ver = studio.chapters.version(vid)
    output_fn(f"\n=== 第 {ch} 章审阅向导（版本 v{vid}）===")
    if m["note"]:
        output_fn(f"停机原因：{m['note']}")
    if ver and ver["parent"]:
        diffs = [d for d in studio.chapters.diff(ver["parent"], vid) if d["op"] != "same"]
        output_fn(f"上轮修订已变更 {len(diffs)} 个段落（完整前后对比已写入 {path}）。")

    while True:
        issues = _sorted_open_blocking(studio, vid)
        if not issues:
            studio.decide("accept")
            output_fn("当前版本没有待处理的阻塞问题，已自动放行定稿。")
            return "accept"

        decisions: dict[int, str] = {}
        idx = 0
        while idx < len(issues):
            cur = studio.db.one("SELECT * FROM issues WHERE id = ?", issues[idx]["id"])
            output_fn(_format_card(studio, cur, idx + 1, len(issues)))
            output_fn(
                "\n请选择操作（或直接输入你的自然语言意见）：\n"
                "  [1] 同意提供的方案，按当前方案执行\n"
                "  [2] 半同意或不同意，结合我的意见再给出一版修改方案\n"
                "  [3] 忽略本条问题（看下一条）\n"
                "  [4] 忽略本章所有剩余问题（直接进入汇总确认）\n"
                "  [q] 退出审阅（暂不推进 worker）"
            )
            ans = (input_fn("> ") or "").strip()
            if ans.lower() in ("q", "quit", "exit"):
                output_fn(f"已退出审阅（已更新的方案均已保存在 {path}）。")
                return None
            if ans == "1":
                mode, _, _ = _effective_mode_and_pids(studio, cur)
                if not mode:
                    output_fn("正在将当前推荐方案整理为结构化可执行指令，请稍候……")
                    await repropose_issue(studio, cur["id"], "采用当前方案中的首选推荐方案，整理为唯一可执行方案")
                    write_review(studio)
                    output_fn("✨ 已整理完毕，请确认下面的可执行方案后按 1 通过：")
                    continue
                decisions[cur["id"]] = "approve"
                idx += 1
                continue
            if ans == "3":
                decisions[cur["id"]] = "ignore"
                idx += 1
                continue
            if ans == "4":
                for rest in issues[idx:]:
                    decisions[rest["id"]] = "ignore"
                break
            feedback = (input_fn("请输入你的修改意见或想法：\n> ") if ans == "2" else ans).strip()
            if not feedback:
                continue
            output_fn("正在结合你的意见重新拟定修改方案，请稍候……")
            await repropose_issue(studio, cur["id"], feedback)
            write_review(studio)
            output_fn(f"✨ 新方案已生成（并已同步更新至 {path}），请确认：")

        # 汇总确认
        text_edits, canon_edits, ignored = [], [], []
        for it in issues:
            row = studio.db.one("SELECT * FROM issues WHERE id = ?", it["id"])
            if decisions.get(row["id"]) == "ignore":
                ignored.append(f"#{row['id']}")
                continue
            mode, pids, ops = _effective_mode_and_pids(studio, row)
            for op in ops:
                canon_edits.append(f"#{row['id']} {describe_canon_op(studio, op)}")
            if mode in FIXABLE:
                scope = ", ".join(pids) if mode == "patch" else "整章重写"
                text_edits.append(f"#{row['id']}（{scope}）")

        output_fn("\n" + "═" * 68)
        output_fn(f"第 {ch} 章审阅执行汇总：")
        output_fn(f"  • 交由 Writer 修改正文：{', '.join(text_edits) or '无'}")
        output_fn(f"  • 自动写入 Canon 设定：{'; '.join(canon_edits) or '无'}")
        output_fn(f"  • 忽略放行：{', '.join(ignored) or '无'}")
        output_fn("═" * 68)
        confirm = (input_fn("确认提交并唤醒后台 worker 执行？ [1/回车 = 确认执行 | r = 重新逐条选择 | q = 取消退出]\n> ") or "").strip()
        if confirm.lower() in ("q", "quit", "exit"):
            output_fn("已取消提交，后台 worker 保持等待。")
            return None
        if confirm.lower() == "r":
            continue
        if confirm in ("", "1", "y", "yes"):
            overall = studio.apply_review_decisions(decisions)
            write_review(studio)
            msg = {
                "revise": "✅ 已提交！后台 worker 将按拍板方案修改正文，并自动跑一次安全复检。",
                "recheck": "✅ 设定已更新！后台 worker 将自动重新复检本章并继续推进。",
                "accept": "✅ 已放行！后台 worker 将直接定稿本章并进入下一章。",
            }[overall]
            output_fn(msg)
            return overall
