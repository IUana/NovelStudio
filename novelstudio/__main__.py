"""命令行入口。worker 进程和交互命令共享同一个 studio.db（WAL 模式）。

  python -m novelstudio --home D:\\novels\\demo start "一个被逐出宗门的少年……"
  python -m novelstudio --home D:\\novels\\cont import --manuscript D:\\draft.txt --chapters 50
  python -m novelstudio --home D:\\novels\\re   import --outline D:\\outline.md --prompt "改成冷硬悬疑风"
  python -m novelstudio --home D:\\novels\\demo worker            # 常驻：推进状态机 + 执行已确认的任务
  python -m novelstudio --home D:\\novels\\demo review            # 交互审阅（设定集 / 粗纲 / 续写接管 / 章节问题统一入口）
  python -m novelstudio --home D:\\novels\\demo export            # 导出成书（默认整本 .md；可加 --format txt / --split）
  python -m novelstudio --home D:\\novels\\demo status
  python -m novelstudio --home D:\\novels\\demo mode collab        # 写作模式：collab 人机协作 / autopilot 自动值守
  python -m novelstudio --home D:\\novels\\demo book new "第二部" -n 40 --brief "主角入京"   # 上一部写完后新开一部
  python -m novelstudio --home D:\\novels\\demo thread promote t_jade   # 部末没收的线索：close 收掉 / promote 升级成跨部
  python -m novelstudio --home D:\\novels\\demo say "林寒现在什么境界"
"""
import argparse
import asyncio
import json
import os
import sys

from .machine import WAITING, Studio
from .review import brief_waiting, interactive_review, render_review, write_review


def make_studio(args) -> Studio:
    from dotenv import load_dotenv
    load_dotenv()
    readonly = args.cmd in ("status", "export", "styles", "mode", "book", "thread") or (args.cmd == "review" and (args.brief or args.print_only))
    if readonly and not os.environ.get("LLM_API_KEY"):
        from .kernel.llm import FakeLLM
        llm = FakeLLM()
    else:
        from .kernel.llm import OpenAICompatLLM
        llm = OpenAICompatLLM()
    return Studio(args.home, llm, n_chapters=args.chapters, target_chars=args.target,
                  auto_approve=args.auto, budget_chars=int(os.environ.get("NS_BUDGET_CHARS", "0")) or None)


async def worker_loop(studio: Studio, poll: float = 2.0):
    """一步一提交。崩溃后重启这个命令就能接着跑；Watchdog 只需要看 machine.heartbeat 是否过期。"""
    shown = None
    while True:
        if await studio.run_tasks():
            continue
        m = studio.machine()
        if studio.db.get("paused") or (m["state"] in WAITING and not studio._can_leave(m)):
            if m["state"] == "DONE":
                print("全书完成。")
                return
            if m["state"] in WAITING:
                token = (m["state"], m["ch"], m["version"])
                if token != shown:
                    path = write_review(studio)
                    print(brief_waiting(studio, path), flush=True)
                    shown = token
            await asyncio.sleep(poll)
            continue
        shown = None
        state = await studio.step()
        m = studio.machine()
        print(f"[第{m['ch']}章] → {state}" + (f"（{m['note']}）" if m["note"] else ""), flush=True)


async def main():
    ap = argparse.ArgumentParser(prog="novelstudio")
    ap.add_argument("--home", required=True)
    ap.add_argument("--chapters", type=int, default=None,
                    help="全书目标总章数（新建默认 30；续写若未指定且原稿已达 30 章则自动顺延 20 章）")
    ap.add_argument("--target", type=int, default=3000)
    ap.add_argument("--auto", action="store_true",
                    help="批处理：所有审批点自动通过，连高危问题也接受（100 章压测 / 评测用；没用 mode 选过模式时生效）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_start = sub.add_parser("start")
    p_start.add_argument("idea")
    p_start.add_argument("--style", "-s", default=None, help="挂载全局文风卡 ID 或作家名（如 preset_luxun / 东野圭吾）")
    p_imp = sub.add_parser("import", help="导入未写完的小说残稿续写，或导入提纲手稿重新构思开书")
    p_imp.add_argument("--manuscript", "-m", default=None, help="未写完的原稿路径（单个 .txt/.md 文件或分章目录）")
    p_imp.add_argument("--outline", "-o", default=None, help="作者提纲或设定手稿路径（.txt/.md）")
    p_imp.add_argument("--prompt", "-p", default="", help="补充续写走向、文风口吻偏好或重构思说明")
    p_imp.add_argument("--style", "-s", default=None, help="叠加或切换全局文风卡 ID / 名称")
    p_imp.add_argument("--no-blend", action="store_true", help="续写挂载外部文风卡时不保留原稿口吻融合，直接整卡替换")
    p_sty = sub.add_parser("styles", help="查看全局文风资产库或将当前小说文风一键沉淀入库")
    p_sty.add_argument("--export-current", action="store_true", help="将当前书已蒸馏文风脱敏沉淀到全局文风库")
    p_sty.add_argument("--name", default="", help="沉淀新文风卡的显示名称")
    sub.add_parser("worker")
    p_rev = sub.add_parser("review", help="统一人工审阅向导（批准或输入自然语言意见重出方案）")
    p_rev.add_argument("--print", dest="print_only", action="store_true", help="只打印完整审阅单，不进入交互输入")
    p_rev.add_argument("--brief", action="store_true", help="只打印精简摘要，不进入交互输入")
    p_exp = sub.add_parser("export", help="导出小说成书（支持整本 .md / .txt 或按章分文件）")
    p_exp.add_argument("--format", "-f", dest="fmt", choices=["md", "txt"], default=None,
                       help="导出格式：md 或 txt（默认 md，或按 --out 后缀推断）")
    p_exp.add_argument("--split", action="store_true", help="按章拆分为独立文件导出")
    p_exp.add_argument("--out", "-o", default=None, help="输出文件路径（整本）或输出目录（--split）")
    p_exp.add_argument("--draft", action="store_true", help="同时导出尚未定稿的最新草稿章节")
    sub.add_parser("status")
    sub.add_parser("mode", help="查看或切换写作模式，在下一个审批点生效").add_argument(
        "preset", nargs="?", choices=["collab", "autopilot", "batch"], default=None)
    p_book = sub.add_parser("book", help="多部连载：list 查看各部；new 在上一部写完后新开一部")
    p_book.add_argument("action", choices=["list", "new"])
    p_book.add_argument("title", nargs="?", default="")
    p_book.add_argument("-n", type=int, default=30, help="新的一部计划写几章")
    p_book.add_argument("--before", default=None, help="放在时间线上某部之前（写前传），如 b1")
    p_book.add_argument("--after", default=None, help="放在时间线上某部之后，默认最后")
    p_book.add_argument("--episodic", action="store_true", help="单元剧：别部的摘要、备注、线索不继承")
    p_book.add_argument("--brief", default="", help="这一部的走向")
    p_thr = sub.add_parser("thread", help="部末处理没收的线索：close 收掉 / promote 升级成跨部线索")
    p_thr.add_argument("action", choices=["close", "promote"])
    p_thr.add_argument("thread_id")
    p_thr.add_argument("--book", default=None, help="promote 时计划在哪一部收")
    sub.add_parser("say").add_argument("text")
    sub.add_parser("confirm").add_argument("task_id", type=int)
    args = ap.parse_args()
    studio = make_studio(args)
    try:
        if args.cmd == "start":
            if args.chapters is not None:
                studio.db.put("n_chapters", args.chapters)
            resolved_style = None
            if args.style:
                hit = studio.style_lib.find_by_name(args.style)
                if not hit:
                    raise ValueError(f"全局文风库未找到「{args.style}」，可用 styles 命令查看可用文风卡")
                resolved_style = hit["id"]
            studio.start(args.idea, style_asset_id=resolved_style)
        elif args.cmd == "import":
            resolved_style = None
            if args.style:
                hit = studio.style_lib.find_by_name(args.style)
                if not hit:
                    raise ValueError(f"全局文风库未找到「{args.style}」，可用 styles 命令查看可用文风卡")
                resolved_style = hit["id"]
            await studio.import_project(manuscript=args.manuscript, outline_doc=args.outline,
                                        prompt=args.prompt, total_chapters=args.chapters,
                                        style_asset_id=resolved_style, blend_style=not args.no_blend)
            path = write_review(studio)
            print(brief_waiting(studio, path))
        elif args.cmd == "styles":
            if args.export_current:
                if not os.environ.get("LLM_API_KEY") and not studio.plan("style"):
                    raise ValueError("当前书籍尚无文风档案，请先配置 LLM_API_KEY")
                saved = await studio.export_style_asset(name=args.name)
                print(f"已沉淀至全局文风资产库：{saved['id']} · {saved['name']}")
            else:
                items = [{"id": a["id"], "name": a["name"], "source": a["source_kind"],
                          "rag_chunks": a["chunk_count"], "tags": a["tags"]}
                         for a in studio.style_lib.list_assets()]
                print(json.dumps(items, ensure_ascii=False, indent=2))
        elif args.cmd == "worker":
            await worker_loop(studio)
        elif args.cmd == "review":
            path = write_review(studio)
            if args.brief:
                print(brief_waiting(studio, path))
            elif args.print_only:
                print(f"{render_review(studio)}（已同步写入 {path}）")
            else:
                await interactive_review(studio)
        elif args.cmd == "export":
            info = studio.export(args.out, fmt=args.fmt, split=args.split, include_draft=args.draft)
            mode = f"按章导出 {info['files']} 个文件" if args.split else f"导出整本（{info['chapters']} 章）"
            print(f"已{mode}，共 {info['chars']:,} 字 → {info['path']}")
        elif args.cmd == "status":
            m = dict(studio.machine())
            m["spent_chars"] = studio.llm.spent()
            if m["state"] == "AWAIT_HUMAN" and m["version"]:
                m["open_issues"] = [dict(r) for r in studio.db.q(
                    "SELECT id, kind, severity, action, edit_mode, pids, message FROM issues "
                    "WHERE version = ? AND status = 'open' AND action != 'none'", m["version"])]
                m["review_file"] = str(write_review(studio))
            elif m["state"] in WAITING and m["state"] != "DONE":
                m["review_file"] = str(write_review(studio))
            m["preset"] = studio.gate_policy()["preset"]
            print(json.dumps(m, ensure_ascii=False, indent=1))
        elif args.cmd == "book":
            from . import hierarchy as h
            if args.action == "new":
                bid = studio.start_book(args.title, args.n, before=args.before, after=args.after,
                                        continuity_mode="episodic" if args.episodic else "sequential", brief=args.brief)
                print(f"已新开一部 {bid}：第 {studio.book_range(bid)[0]}–{studio.book_range(bid)[1]} 章。运行 worker 生成本部粗纲。")
            else:
                for b in studio.db.q("SELECT * FROM books ORDER BY timeline_order"):
                    a, z = studio.book_range(b["id"])
                    left = studio.canon.open_book_threads(b["id"])
                    print(f"{b['id']}《{b['title']}》 时间线第 {b['timeline_order']} 位 · {b['continuity_mode']} · "
                          f"第 {a}–{z} 章 · 引入配角 {len(h.cast_of(studio.db, b['id']))} 个"
                          + (f" · 未收线索 {len(left)} 条" if left else ""))
        elif args.cmd == "thread":
            if args.action == "close":
                studio.close_thread(args.thread_id)
            else:
                studio.promote_thread(args.thread_id, args.book)
            print("已处理。")
        elif args.cmd == "mode":
            pol = studio.set_mode(args.preset, via="cli") if args.preset else studio.gate_policy()
            print(json.dumps(pol, ensure_ascii=False, indent=1))
        elif args.cmd == "say":
            from .router import Router
            print(json.dumps(await Router(studio).handle(args.text), ensure_ascii=False, indent=1))
        elif args.cmd == "confirm":
            from .router import Router
            Router(studio).confirm(args.task_id)
    except ValueError as e:
        print(f"操作无效：{e}", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    asyncio.run(main())
