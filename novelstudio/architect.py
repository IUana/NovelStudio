"""Story Architect：设定集、粗纲、滚动细纲。输出全部是 typed 契约，validate 把不合法的结构挡在入库之前。"""
from .canon import ID_RE, KINDS, SLOTS
from .kernel.tools import ToolError
from .workers import Role, arr, obj

BIBLE_SYSTEM = """你是小说策划（Story Architect），根据创意、提纲手稿或已写残稿整理长篇小说的设定集（支持修仙玄幻、武侠、悬疑、都市、科幻、历史等任意题材）。
要求：
- 实体 id 用小写英文加下划线（如 c_linhan、l_qingyun），人物 c_ 开头、地点 l_、物品 i_、功法或核心技能 t_、势力或组织 f_。
- 境界/等级表 realms：有明确等级阶梯的题材按从低到高排列（如 ["练气","筑基","金丹"]）；无等级体系的题材（如悬疑、都市、历史）填 []。
- initial 写第 0 章（开篇前）的初始状态，槽位只能用：境界、位置、生死、目标、伤势、持有物、关系、已知信息。
  伤势/持有物/关系/已知信息必须带 key（部位 / 物品 id / 对方 id / 秘密的简短名）；位置的 value 用地点实体 id。
- threads 登记主要伏笔：计划在第几章埋（plant_ch）、第几章回收（payoff_ch，须满足 1 ≤ plant_ch ≤ payoff_ch ≤ n_chapters）。
- 若输入带有 manuscript_digest（已写残稿材料）或 outline_material（作者提纲手稿）：必须完整收录已出场的核心人物、地点、物品与未完悬念；当原提纲与已写残稿正文冲突时，一律以残稿正文既成事实为准。
- 若输入里带有 current_bible 和 author_feedback，请在原设定集基础上按作者意见修改后提交完整设定集。
用 submit_bible 提交。"""

OUTLINE_SYSTEM = """你是小说策划（Story Architect），根据设定集规划章节粗纲：每章一句话梗概，标注所属的幕（act）与章节标题（title）。
要求：
- 章节编号必须严格覆盖 from_ch（默认 1）到 n_chapters 的每一章，不多不少。
- 若输入带有 written_summaries 与 state_at_cutoff（残稿续写模式）：前文已完成定稿，请紧接第 from_ch - 1 章结尾的悬念、人物状态与未回收伏笔规划后续章节；若同时提供了 outline_material（原提纲），在不与已写正文事实冲突的前提下吸收其后续走向，冲突处以已写正文为准。
- 若输入带有 outline_material（提纲重构思模式）：将其梳理扩充为节奏完整、伏笔埋设/回收章节对齐的逐章粗纲。
- 若输入带有 style_craft（目标文风章法）：在设计每章切入角度、节奏疏密与章末悬念钩子时贴合该章法特征（不改变核心设定事实）。
- 若输入里带有 current_outline 和 author_feedback，请在原粗纲基础上按作者意见修改后提交完整粗纲。
- 若输入带有 book（系列里新开的一部）：只规划这一部（from_ch 到 n_chapters）。previous_books 是本部能看到的前作提要，
  state_at_start 是主要人物在本部开头的状态，series_threads 是跨部的未收线索；按 book.brief 的方向规划，不要与这些冲突。
  - cast_import：要从别的部带回本部的配角 id，只能从 cast_candidates 里选；不在名单里的别部配角在本部不存在。
  - threads：本部新埋的线索（id 用小写英文，plant_ch / payoff_ch 在本部范围内）。打算跨部回收的标 scope="series"，
    payoff_ch 可以不填，planned_payoff_book 写计划在哪一部收（不确定就不填）。
- volumes（可选）：一部分上中下卷时，按顺序给出每卷的 title 和起止章（from_ch、to_ch），首尾相接覆盖全部章节。
用 submit_outline 提交。"""

CH_PLAN_SYSTEM = """你是小说策划（Story Architect），为即将开写的这一章写细纲。
输入里有粗纲、已登记的地点表（locations）与人物表（characters）、当前 canon 状态、到期线索和近几章摘要。
- 细纲由若干场景（scenes）和节拍（beats）组成；每个节拍写清楚发生什么、谁在场、推进哪条线索。
- 若输入带有 style_craft（目标文风章法）：请按其场面切入习惯、对话与动作穿插节奏及章末留白/钩子技法编排本章场景与节拍。
- 场景的 location 只能从输入 locations 里选已登记的地点 id（山道、石桥等具体子场景写在节拍文字里，location 填所属或最近的大地点 id）；
  characters 只能从输入 characters 里选已登记的人物 id，需要新配角或差役时在节拍文字里描述，不要放进 characters。
- story_day 是本章开始时的故事内天数（第 0 章 = 第 0 天），必须不小于上一章。
- 若输入带有 rejected_plan 和 author_feedback / beat_notes（节拍 id → 批注）：这是作者退回的上一版细纲和修改意见，
  请在它的基础上按意见修改后提交完整细纲。
- 可以先用 lookup_entity 查人物当前状态。用 submit_ch_plan 提交。"""

BIBLE_SCHEMA = obj(["title", "premise", "realms", "entities", "initial", "threads"],
                   title="string", premise="string", realms=arr("string"),
                   entities=arr(obj(["id", "kind", "name"], id="string", kind={"enum": list(KINDS)}, name="string",
                                    aliases=arr("string"), tier={"enum": ["main", "minor"]})),
                   initial=arr(obj(["entity", "slot", "value"], entity="string", slot="string", key="string",
                                   value="string")),
                   threads=arr(obj(["id", "title", "plant_ch", "payoff_ch"], id="string", title="string",
                                   plant_ch="integer", payoff_ch="integer")),
                   rules=arr(obj(["kind", "key", "value"], kind="string", key="string", value="string")))

OUTLINE_SCHEMA = obj(["chapters"], chapters=arr(obj(["ch", "summary"], ch="integer", title="string",
                                                     summary="string", act="string")),
                     volumes=arr(obj(["from_ch", "to_ch"], title="string", from_ch="integer", to_ch="integer")),
                     cast_import=arr("string"),
                     threads=arr(obj(["id", "title", "plant_ch"], id="string", title="string", plant_ch="integer",
                                     payoff_ch="integer", scope={"enum": ["book", "series"]},
                                     planned_payoff_book="string")))

CH_PLAN_SCHEMA = obj(["scenes", "beats", "story_day"],
                     scenes=arr(obj(["id", "location", "characters"], id="string", location="string",
                                    characters=arr("string"))),
                     beats=arr(obj(["id", "scene", "text"], id="string", scene="string", text="string",
                                   threads=arr(obj(["thread", "kind"], thread="string",
                                                   kind={"enum": ["plant", "advance", "resolve"]})))),
                     story_day="integer")


def check_slot(slot, key, value, realms):
    if slot not in SLOTS:
        raise ToolError(f"槽位「{slot}」不存在，只能用：{'、'.join(SLOTS)}")
    if SLOTS[slot] and not key:
        raise ToolError(f"槽位「{slot}」必须带 key")
    if slot == "境界" and realms and not any((value or "").startswith(r) for r in realms):
        raise ToolError(f"境界「{value}」不在境界表 {realms} 里")


def validate_bible(out, task):
    ids = [e["id"] for e in out["entities"]]
    if len(ids) != len(set(ids)):
        raise ToolError("实体 id 有重复")
    bad = [i for i in ids if not ID_RE.match(i)]
    if bad:
        raise ToolError(f"这些 id 不合规范（小写英文、数字、下划线）：{bad}")
    loc_by_name = {e["name"]: e["id"] for e in out["entities"] if e["kind"] == "location"}
    loc_ids = {e["id"] for e in out["entities"] if e["kind"] == "location"}
    for s in out["initial"]:
        if s["entity"] not in ids:
            raise ToolError(f"initial 引用了不存在的实体 {s['entity']}")
        check_slot(s["slot"], s.get("key"), s["value"], out["realms"])
        if s["slot"] == "位置" and s["value"] not in loc_ids:
            if s["value"] in loc_by_name:
                s["value"] = loc_by_name[s["value"]]
            else:
                raise ToolError(f"initial 中 {s['entity']} 的位置「{s['value']}」不在地点实体表 {sorted(loc_ids)} 里")
    n = task["n_chapters"]
    t_ids = [t["id"] for t in out["threads"]]
    if len(t_ids) != len(set(t_ids)):
        raise ToolError("线索 id 有重复")
    for t in out["threads"]:
        if not (1 <= t["plant_ch"] <= t["payoff_ch"] <= n):
            raise ToolError(f"线索 {t['id']} 的章节不合法：需要 1 ≤ 埋设章 ≤ 回收章 ≤ {n}")


def validate_outline(out, task):
    first, last = task.get("from_ch", 1), task["n_chapters"]
    want = list(range(first, last + 1))
    got = sorted(c["ch"] for c in out["chapters"])
    if got != want:
        raise ToolError(f"章节编号必须正好是 {want[0]}–{want[-1]}，你给的是 {got[:5]}…（共 {len(got)} 章）")
    vols = out.get("volumes") or []
    if vols:
        expect = first
        for v in vols:
            if v["from_ch"] != expect or v["to_ch"] < v["from_ch"]:
                raise ToolError(f"卷必须按顺序首尾相接：下一卷应从第 {expect} 章开始，你给的是 {v['from_ch']}–{v['to_ch']}")
            expect = v["to_ch"] + 1
        if expect != last + 1:
            raise ToolError(f"卷没有覆盖到第 {last} 章")
    allowed = {c["id"] for c in task.get("cast_candidates", [])}
    bad = [e for e in out.get("cast_import") or [] if e not in allowed]
    if bad:
        raise ToolError(f"cast_import 只能从 cast_candidates 里选，这些不在名单里：{bad}")
    taken = set(task.get("existing_threads", []))
    for t in out.get("threads") or []:
        if not ID_RE.match(t["id"]) or t["id"] in taken:
            raise ToolError(f"线索 id「{t['id']}」不合规范或已被占用")
        taken.add(t["id"])
        if not first <= t["plant_ch"] <= last:
            raise ToolError(f"线索 {t['id']} 的埋设章必须在本部范围 {first}–{last} 内")
        pay = t.get("payoff_ch")
        if t.get("scope", "book") == "book" and (pay is None or not t["plant_ch"] <= pay <= last):
            raise ToolError(f"book 级线索 {t['id']} 必须在本部内回收（{t['plant_ch']} ≤ payoff_ch ≤ {last}），"
                            f"要跨部回收请标 scope=series")


def make_validate_ch_plan(canon):
    def validate(out, task):
        # 报错文本会原样给模型看：可选列表只列视图内可见的，否则一次校验失败就把别部配角名单全漏出去（D43）
        ents = canon.entities()
        valid_locs = [f"{r['id']}({r['name']})" for r in ents if r["kind"] == "location"]
        valid_chars = [f"{r['id']}({r['name']})" for r in ents if r["kind"] == "character"]
        scene_ids = {s["id"] for s in out["scenes"]}
        for s in out["scenes"]:
            loc = canon.resolve(s["location"])
            loc_ent = canon.entity(loc) if loc else None
            if not loc_ent or loc_ent["kind"] != "location":
                raise ToolError(f"场景 {s['id']} 的地点「{s['location']}」不是已登记的地点 id；"
                                f"可选地点：{', '.join(valid_locs)}（具体子场景写在节拍文字里）")
            s["location"] = loc
            resolved_chars, unknown = [], []
            for c in s["characters"]:
                cid = canon.resolve(c)
                cent = canon.entity(cid) if cid else None
                if not cent or cent["kind"] != "character":
                    unknown.append(c)
                elif cid not in resolved_chars:
                    resolved_chars.append(cid)
            if unknown:
                raise ToolError(f"场景 {s['id']} 里有未登记的人物 {unknown}；"
                                f"可选人物：{', '.join(valid_chars)}（龙套配角写在节拍文字里，不要放进 characters）")
            s["characters"] = resolved_chars
        if not out["beats"]:
            raise ToolError("至少要有一个节拍")
        threads = {t["id"] for t in canon.threads()}
        for b in out["beats"]:
            if b["scene"] not in scene_ids:
                raise ToolError(f"节拍 {b['id']} 指向不存在的场景 {b['scene']}")
            for t in b.get("threads", []):
                if t["thread"] not in threads:
                    raise ToolError(f"节拍 {b['id']} 引用了未登记的线索 {t['thread']}；可选线索：{sorted(threads)}")
        if out["story_day"] < task.get("min_story_day", 0):
            raise ToolError(f"story_day 不能早于上一章（{task['min_story_day']}）")
    return validate


BIBLE = Role("architect_bible", BIBLE_SYSTEM, "submit_bible", BIBLE_SCHEMA, validate_bible)
OUTLINE = Role("architect_outline", OUTLINE_SYSTEM, "submit_outline", OUTLINE_SCHEMA, validate_outline)


def ch_plan_role(canon) -> Role:
    return Role("architect_ch_plan", CH_PLAN_SYSTEM, "submit_ch_plan", CH_PLAN_SCHEMA,
                make_validate_ch_plan(canon), tools=("lookup_entity", "search_canon"), max_steps=16)


def apply_bible(studio, bible: dict):
    """设定集写进 canon：实体、境界表、规则、第 0 章初始状态（source=bible）、伏笔登记。幂等可重入，保留已导入章节增量。"""
    import json
    canon, db = studio.canon, studio.db
    with db.tx():
        db.x("DELETE FROM deltas WHERE ch = 0 AND source = 'bible'")
        db.x("DELETE FROM world_rules")
        for e in bible["entities"]:
            cur = canon.entity(e["id"])
            if cur:
                aliases = list(dict.fromkeys([*json.loads(cur["aliases"]), *e.get("aliases", [])]))
                db.x("UPDATE entities SET kind = ?, name = ?, aliases = ?, tier = ?, status = 'active' WHERE id = ?",
                     e["kind"], e["name"], json.dumps(aliases, ensure_ascii=False), e.get("tier", "main"), e["id"])
            else:
                canon.add_entity(e["id"], e["kind"], e["name"], e.get("aliases", []), tier=e.get("tier", "main"))
        canon.set_realms(bible.get("realms", []))
        for r in bible.get("rules", []):
            db.x("INSERT OR REPLACE INTO world_rules(kind, key, value, rank) VALUES (?,?,?,0)",
                 r["kind"], r["key"], r["value"])
        for s in bible["initial"]:
            val = canon.resolve(s["value"]) if s["slot"] == "位置" and canon.resolve(s["value"]) else s["value"]
            canon.add_delta(0, s["entity"], s["slot"], "set", val, s.get("key", ""), source="bible")
        for t in bible["threads"]:
            db.x("INSERT INTO threads(id, title, plant_ch, payoff_ch) VALUES (?,?,?,?) "
                 "ON CONFLICT(id) DO UPDATE SET title = excluded.title, plant_ch = excluded.plant_ch, "
                 "payoff_ch = excluded.payoff_ch", t["id"], t["title"], t["plant_ch"], t["payoff_ch"])
        canon.replay()