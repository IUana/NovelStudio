"""Writer：写章节正文、按段落打 patch。两个角色，两份契约。"""
from .kernel.tools import ToolError
from .workers import Role, arr, obj

DRAFT_SYSTEM = """你是网文作者（Writer），按细纲写这一章的正文。
- context pack 里「登场实体当前状态」是硬约束：伤没好就不能用那只手发力，死了的人不能出场，
  不知道的秘密不能拿来行动。如果要改变状态，必须在正文里写出变化的过程。
- 若 context pack 里提供了「写作风格与口吻锚点」，必须严格保持一致的人称视角（POV）、引号制式、段落呼吸感和在场角色说话口吻，并避开禁用违和词；原稿锚点仅用于对齐文风质感，不可照抄其中的旧情节。
- 每个节拍都要写到；场景顺序按细纲来。不要写章节标题。
- 正文按段落提交，每段标明属于哪个场景。总字数接近 target_chars。
- 拿不准时用 lookup_entity 补查。用 submit_chapter 提交。"""

PATCH_SYSTEM = """你是网文作者（Writer），按编辑意见修改指定的段落。
- 只能改 targets 里列出的段落（按 pid）；其余段落已锁定，neighbors 只用来衔接语气。
- 每条修改都要解决对应的问题，同时保持与周边段落及 style_guide（若有）一致的人称视角和人物口吻，不要引入新的设定或事实。
- 一段可以改写成多段（用空行分隔），也可以给空字符串删掉这一段。用 submit_patch 提交。"""

DRAFT_SCHEMA = obj(["paragraphs"], paragraphs=arr(obj(["scene", "text"], scene="string", text="string")))
PATCH_SCHEMA = obj(["patches"], patches=arr(obj(["pid", "text"], pid="string", text="string")))


def validate_draft(out, task):
    scenes = {s["id"] for s in task["plan"]["scenes"]}
    bad = {p["scene"] for p in out["paragraphs"]} - scenes
    if bad:
        raise ToolError(f"这些段落的 scene 不在细纲里：{sorted(bad)}")
    n = sum(len(p["text"]) for p in out["paragraphs"])
    lo, hi = int(task["target_chars"] * 0.6), int(task["target_chars"] * 1.6)
    if not lo <= n <= hi:
        raise ToolError(f"正文 {n} 字，不在 {lo}–{hi} 之间。请调整篇幅后重新提交")


def validate_patch(out, task):
    allowed = set(task["targets"])
    bad = {p["pid"] for p in out["patches"]} - allowed
    if bad:
        raise ToolError(f"只能修改 {sorted(allowed)}，这些段落已锁定：{sorted(bad)}")
    if not out["patches"]:
        raise ToolError("至少要修改一段")


DRAFT = Role("writer_draft", DRAFT_SYSTEM, "submit_chapter", DRAFT_SCHEMA, validate_draft,
             tools=("lookup_entity", "search_canon"))
PATCH = Role("writer_patch", PATCH_SYSTEM, "submit_patch", PATCH_SCHEMA, validate_patch,
             tools=("lookup_entity", "get_fact"))


def patch_task(studio, ch, vid, issues: list[dict]) -> dict:
    """组装 patch 任务：目标段落 + 前后各一段只读邻居 + 问题清单（含证据）。"""
    paras = studio.chapters.paragraphs(vid)
    order = [p["pid"] for p in paras]
    text = {p["pid"]: p["text"] for p in paras}
    targets = list(dict.fromkeys(pid for i in issues for pid in i["pids"]))
    near = {order[j] for pid in targets for j in (order.index(pid) - 1, order.index(pid) + 1)
            if 0 <= j < len(order)} - set(targets)
    canon = studio.canon_for(ch)
    out = {"ch": ch,
           "issues": [{"message": i["message"], "proposal": i["proposal"], "pids": i["pids"],
                       "facts": [canon.describe(f) for f in map(canon.fact, i["fact_ids"]) if f]} for i in issues],
           "targets": {pid: text[pid] for pid in targets},
           "neighbors": {pid: text[pid] for pid in order if pid in near}}
    style = studio.plan("style")
    if style:
        m = style.get("metrics") or {}
        out["style_guide"] = {
            "pov": m.get("pov", "third"),
            "narrative_voice": style.get("narrative_voice", ""),
            "banned_words": style.get("banned_words", []),
            "character_voices": {canon.label(v["entity"]): v["voice"] for v in style.get("character_voices", [])},
        }
    return out