"""FastAPI：AI Novel Studio 工作台后端（支持多书架管理、残稿/提纲上传导入、成书导出与内嵌异步状态机推进）。

运行：
  $env:NS_HOME = "D:\\novels\\demo"   # 或设 $env:NS_ROOT = "D:\\novels"
  uvicorn novelstudio.api:app --port 8765
"""
import asyncio
import base64
import json
import os
import re
import traceback
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from . import gates
from . import hierarchy as h
from .editor import describe_canon_op, repropose_issue
from .ingest import cutoff_snapshot
from .machine import WAITING, Studio
from .router import Router
from .snapshot import book_list, chapter_list, snapshot
from .style_distiller import (
    UnfamiliarAuthorError,
    WebDistillInsufficientError,
    distill_famous_author,
    distill_local_corpus,
    distill_web_source,
    preview_style_sandbox,
)
from .style_library import StyleLibrary


def rows(rs):
    return [dict(r) for r in rs]


def _safe_slug(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\s]+', "_", (name or "").strip()).strip(" ._")
    return cleaned[:48] or f"novel_{int(asyncio.get_event_loop().time())}"


class WorkspaceManager:
    """管理书架根目录下的多个小说工程（每个子目录对应一个独立的 Studio / studio.db），并提供内嵌协程推进器。"""

    def __init__(self, initial_studio: Studio | None = None, *, root: Path | None = None,
                 llm_factory=None, embedder=None, web_fetcher=None):
        self._studios: dict[str, Studio] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._status: dict[str, dict] = {}
        self._llm_factory = llm_factory
        self._web_fetcher = web_fetcher

        if initial_studio is not None:
            pid = initial_studio.home.name
            self.root = root or initial_studio.home.parent
            self.style_lib = initial_studio.style_lib
            if embedder is not None:
                self.style_lib.embedder = embedder
            self._studios[pid] = initial_studio
            self.active_id = pid
        else:
            self.root = root or Path("novels")
            self.root.mkdir(parents=True, exist_ok=True)
            self.style_lib = StyleLibrary(self.root, embedder=embedder)
            self.active_id = ""
            discovered = self._discover_ids()
            if discovered:
                self.active_id = "demo" if "demo" in discovered else discovered[0]

    def _make_llm(self):
        if self._llm_factory:
            return self._llm_factory()
        from dotenv import load_dotenv
        load_dotenv()
        if os.environ.get("LLM_API_KEY"):
            from .kernel.llm import OpenAICompatLLM
            return OpenAICompatLLM()
        from .kernel.llm import FakeLLM
        return FakeLLM()

    def _discover_ids(self) -> list[str]:
        if not self.root.exists():
            return list(self._studios.keys())
        found = [p.name for p in sorted(self.root.iterdir()) if p.is_dir() and (p / "studio.db").exists()]
        for k in self._studios:
            if k not in found:
                found.append(k)
        return found

    def get_studio(self, project_id: str | None = None) -> Studio:
        pid = project_id or self.active_id
        if not pid:
            ids = self._discover_ids()
            pid = ids[0] if ids else "default_novel"
            self.active_id = pid
        if pid not in self._studios:
            home = self.root / pid
            n_ch_env = int(os.environ.get("NS_CHAPTERS", "30")) if not (home / "studio.db").exists() else None
            self._studios[pid] = Studio(
                home, self._make_llm(), n_chapters=n_ch_env,
                style_root=self.root, embedder=self.style_lib.embedder,
            )
        return self._studios[pid]

    @property
    def current(self) -> Studio:
        return self.get_studio(self.active_id)

    def select(self, project_id: str) -> Studio:
        s = self.get_studio(project_id)
        self.active_id = project_id
        return s

    def list_projects(self) -> list[dict]:
        out = []
        for pid in self._discover_ids():
            s = self.get_studio(pid)
            bible = s.plan("bible") or {}
            style_p = s.plan("style") or {}
            m = dict(s.machine())
            onboard = s.db.get("onboard")
            finals = s.chapters.finals()
            r_stat = self._status.get(pid, {"running": False, "stage": "", "error": None})
            out.append({
                "id": pid,
                "path": str(s.home),
                "title": bible.get("title") or pid,
                "premise": (bible.get("premise") or s.db.get("idea") or "")[:140],
                "style_name": style_p.get("asset_name") or ("原稿文风" if style_p else ""),
                "state": m["state"],
                "ch": m["ch"],
                "n_chapters": s.n,
                "finals_count": len(finals),
                "onboard": onboard,
                "runner": r_stat,
                "is_active": pid == self.active_id,
            })
        return out

    def runner_info(self, pid: str | None = None) -> dict:
        key = pid or self.active_id
        task = self._tasks.get(key)
        base = dict(self._status.get(key) or {"running": False, "stage": "", "error": None})
        base["running"] = bool(task and not task.done())
        return base

    def launch_background(self, pid: str, coro_fn, label: str = "推进状态机"):
        existing = self._tasks.get(pid)
        if existing and not existing.done():
            return False

        async def _wrap():
            self._status[pid] = {"running": True, "stage": label, "error": None}
            try:
                await coro_fn()
                self._status[pid] = {"running": False, "stage": "done", "error": None}
            except Exception as exc:
                self._status[pid] = {"running": False, "stage": "failed", "error": str(exc)}

        self._tasks[pid] = asyncio.create_task(_wrap())
        return True


class ErrorsAsJson:
    """未捕获的异常（模型连续输出坏 JSON、后端 bug……）转成带 detail 的 500。
    必须挂在 CORS 里面：Starlette 兜底的 500 在 CORS 外层生成，没有跨域头，
    浏览器那边只能看到 Failed to fetch，作者不知道后端到底哪里出错。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def _send(msg):
            nonlocal started
            started = started or msg["type"] == "http.response.start"
            await send(msg)

        try:
            await self.app(scope, receive, _send)
        except Exception as e:
            if started:   # 响应已经开始发了（例如 SSE 中途出错），只能让连接断掉
                raise
            traceback.print_exc()
            await JSONResponse({"detail": f"{type(e).__name__}: {e}"}, status_code=500)(scope, receive, send)


def create_app(studio_or_mgr: Studio | WorkspaceManager) -> FastAPI:
    mgr = studio_or_mgr if isinstance(studio_or_mgr, WorkspaceManager) else WorkspaceManager(studio_or_mgr)

    app = FastAPI(title="AI Novel Studio API")
    app.add_middleware(ErrorsAsJson)   # 先加的在里层：要在 CORS 里面，错误响应才带跨域头
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def S() -> Studio:
        return mgr.current

    def new_project_preset(body: dict) -> str:
        """界面上新建 / 导入的工程默认人机协作：作者在界面里写书，期望每个审批点都停下等他。
        没选过模式时的 classic 只留给 CLI 和老工程——它让细纲、回灌自动放行，
        回灌一次核准会连写后面好几章（第 5 步真模型实测时踩到）。在建库之前校验，免得留下空工程。"""
        preset = body.get("preset") or "collab"
        if preset not in gates.UI_PRESETS:
            raise HTTPException(400, f"新工程的写作模式只能是 {', '.join(gates.UI_PRESETS)}")
        return preset

    @app.get("/")
    def root_health():
        s = S()
        bible = s.plan("bible") or {}
        return {
            "service": "AI Novel Studio API",
            "status": "ok",
            "active_project": mgr.active_id,
            "book_title": bible.get("title") or s.home.name,
            "docs_url": "/docs",
        }

    # ---------- 多书架项目管理 ----------
    @app.get("/api/projects")
    def list_projects():
        return {"root": str(mgr.root), "active_id": mgr.active_id, "projects": mgr.list_projects()}

    @app.post("/api/projects/select")
    def select_project(body: dict = Body(...)):
        pid = (body.get("project_id") or "").strip()
        if not pid:
            raise HTTPException(400, "project_id 不能为空")
        mgr.select(pid)
        return {"ok": True, "active_id": mgr.active_id}

    @app.post("/api/projects/create")
    async def create_project(body: dict = Body(...)):
        idea = (body.get("idea") or "").strip()
        if not idea:
            raise HTTPException(400, "请输入一句话核心创意（idea）")
        preset = new_project_preset(body)
        slug = _safe_slug(body.get("project_id") or body.get("title") or idea[:12])
        n_chapters = int(body.get("n_chapters") or 30)
        home = mgr.root / slug
        if (home / "studio.db").exists():
            slug = f"{slug}_{len(mgr.list_projects()) + 1}"
            home = mgr.root / slug
        studio = Studio(
            home, mgr._make_llm(), n_chapters=n_chapters,
            style_root=mgr.root, embedder=mgr.style_lib.embedder,
        )
        studio.db.put("n_chapters", n_chapters)
        studio.set_mode(preset, via="create")
        style_asset_id = (body.get("style_asset_id") or "").strip() or None
        try:
            studio.start(idea, style_asset_id=style_asset_id)
        except ValueError as e:
            raise HTTPException(400, str(e))
        mgr._studios[slug] = studio
        mgr.active_id = slug

        if body.get("auto_run", True):
            mgr.launch_background(slug, lambda: studio.step(), label="Architect 正在构思世界圣经 (BIBLE)…")
        return {"ok": True, "project_id": slug}

    @app.post("/api/projects/import")
    async def import_new_or_current(body: dict = Body(...)):
        slug = _safe_slug(body.get("project_id") or body.get("title") or "continued_novel")
        create_new = body.get("create_new", True)
        if create_new:
            preset = new_project_preset(body)
            home = mgr.root / slug
            if (home / "studio.db").exists():
                slug = f"{slug}_{len(mgr.list_projects()) + 1}"
                home = mgr.root / slug
            total_ch = body.get("total_chapters")
            studio = Studio(
                home, mgr._make_llm(), n_chapters=int(total_ch) if total_ch else 30,
                style_root=mgr.root, embedder=mgr.style_lib.embedder,
            )
            studio.set_mode(preset, via="create")
            mgr._studios[slug] = studio
            mgr.active_id = slug
        else:
            studio = S()
            slug = mgr.active_id

        upload_dir = studio.home / "_uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)

        manuscript_src = body.get("manuscript_path") or body.get("manuscript")
        outline_src = body.get("outline_path") or body.get("outline")

        # 支持浏览器上传多文件或粘贴纯文本
        m_files = body.get("manuscript_files") or []
        m_text = (body.get("manuscript_text") or "").strip()
        if m_files:
            if len(m_files) == 1:
                fp = upload_dir / _safe_slug(m_files[0].get("name") or "manuscript.md")
                if fp.suffix.lower() not in (".txt", ".md"):
                    fp = fp.with_suffix(".md")
                fp.write_text(m_files[0].get("content", ""), encoding="utf-8")
                manuscript_src = str(fp)
            else:
                ch_dir = upload_dir / "chapters"
                ch_dir.mkdir(parents=True, exist_ok=True)
                for idx, mf in enumerate(m_files, 1):
                    fname = _safe_slug(mf.get("name") or f"{idx:03d}.md")
                    if Path(fname).suffix.lower() not in (".txt", ".md"):
                        fname = f"{fname}.md"
                    (ch_dir / fname).write_text(mf.get("content", ""), encoding="utf-8")
                manuscript_src = str(ch_dir)
        elif m_text:
            fp = upload_dir / "pasted_manuscript.md"
            fp.write_text(m_text, encoding="utf-8")
            manuscript_src = str(fp)

        o_text = (body.get("outline_text") or "").strip()
        if o_text:
            ofp = upload_dir / "pasted_outline.md"
            ofp.write_text(o_text, encoding="utf-8")
            outline_src = str(ofp)

        prompt = body.get("prompt") or ""
        total_chapters = int(body["total_chapters"]) if body.get("total_chapters") else None
        style_asset_id = (body.get("style_asset_id") or "").strip() or None
        blend_style = bool(body.get("blend_style", True))

        if body.get("background", True):
            mgr.launch_background(
                slug,
                lambda: studio.import_project(
                    manuscript=manuscript_src,
                    outline_doc=outline_src,
                    prompt=prompt,
                    total_chapters=total_chapters,
                    style_asset_id=style_asset_id,
                    blend_style=blend_style,
                ),
                label="正在执行残稿/提纲导入与文风蒸馏流水线…",
            )
            return {"ok": True, "project_id": slug, "background": True}

        res = await studio.import_project(
            manuscript=manuscript_src,
            outline_doc=outline_src,
            prompt=prompt,
            total_chapters=total_chapters,
            style_asset_id=style_asset_id,
            blend_style=blend_style,
        )
        return {"ok": True, "project_id": slug, "onboard": res}

    # ---------- 全局文风资产库、三通道蒸馏与 200 字试写沙盒 ----------
    @app.get("/api/styles")
    def list_styles():
        return {
            "assets": mgr.style_lib.list_assets(),
            "embed_configured": mgr.style_lib.embedder.is_configured(),
            "active_book_style": S().plan("style"),
        }

    @app.get("/api/styles/{asset_id}")
    def get_style_asset(asset_id: str):
        asset = mgr.style_lib.get_asset(asset_id)
        if not asset:
            raise HTTPException(404, f"找不到文风卡：{asset_id}")
        return {**asset, "chunks": mgr.style_lib.list_chunks(asset_id, limit=30)}

    @app.delete("/api/styles/{asset_id}")
    def remove_style_asset(asset_id: str):
        try:
            ok = mgr.style_lib.delete_asset(asset_id)
        except ValueError as e:
            raise HTTPException(400, str(e))
        if not ok:
            raise HTTPException(404, f"找不到文风卡：{asset_id}")
        return {"ok": True}

    @app.post("/api/styles/distill/author")
    async def api_distill_author(body: dict = Body(...)):
        llm = S().llm
        try:
            asset = await distill_famous_author(
                mgr.style_lib,
                llm,
                author=body.get("author", ""),
                work=body.get("work", ""),
                extra_hint=body.get("extra_hint", ""),
                card_name=body.get("card_name", ""),
            )
            return {"ok": True, "asset": asset}
        except UnfamiliarAuthorError as e:
            raise HTTPException(422, {
                "code": "UNFAMILIAR_AUTHOR",
                "message": str(e),
                "author": e.author,
                "work": e.work,
                "fallback": ["local_rag", "web"],
            })
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/styles/distill/local")
    async def api_distill_local(body: dict = Body(...)):
        llm = S().llm
        upload_dir = mgr.style_lib.dir / "_uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        source_path = (body.get("source_path") or "").strip() or None
        raw_text = (body.get("raw_text") or "").strip()
        files = body.get("files") or []

        if files:
            if len(files) == 1:
                f0 = files[0]
                orig_name = f0.get("name") or "corpus.txt"
                ext = Path(orig_name).suffix.lower()
                if ext not in (".txt", ".md", ".epub"):
                    ext = ".txt"
                fp = upload_dir / f"{_safe_slug(Path(orig_name).stem)}{ext}"
                if f0.get("encoding") == "base64":
                    b64_str = (f0.get("content") or "").split(",")[-1]
                    fp.write_bytes(base64.b64decode(b64_str))
                else:
                    fp.write_text(f0.get("content") or "", encoding="utf-8")
                source_path = str(fp)
            else:
                batch_dir = upload_dir / f"corpus_{int(asyncio.get_event_loop().time())}"
                batch_dir.mkdir(parents=True, exist_ok=True)
                for idx, mf in enumerate(files, 1):
                    orig_name = mf.get("name") or f"{idx:03d}.txt"
                    ext = Path(orig_name).suffix.lower()
                    if ext == ".epub" and mf.get("encoding") == "base64":
                        # 若多文件里含 epub，直接取第一个 epub 为主语料
                        fp = batch_dir / f"{_safe_slug(Path(orig_name).stem)}.epub"
                        fp.write_bytes(base64.b64decode((mf.get("content") or "").split(",")[-1]))
                        source_path = str(fp)
                        break
                    fname = f"{idx:03d}_{_safe_slug(Path(orig_name).stem)}.txt"
                    (batch_dir / fname).write_text(mf.get("content") or "", encoding="utf-8")
                if not source_path:
                    source_path = str(batch_dir)

        try:
            asset = await distill_local_corpus(
                mgr.style_lib,
                llm,
                source_path=source_path,
                raw_text=raw_text if not source_path else "",
                title=body.get("title", ""),
                extra_hint=body.get("extra_hint", ""),
                max_chunks=int(body.get("max_chunks") or 100),
            )
            return {"ok": True, "asset": asset}
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/styles/distill/web")
    async def api_distill_web(body: dict = Body(...)):
        llm = S().llm
        urls = body.get("urls") or []
        if isinstance(urls, str):
            urls = [u.strip() for u in re.split(r"[\r\n,，]+", urls) if u.strip()]
        try:
            asset = await distill_web_source(
                mgr.style_lib,
                llm,
                query=body.get("query", ""),
                urls=urls,
                extra_hint=body.get("extra_hint", ""),
                card_name=body.get("card_name", ""),
                web_fetcher=mgr._web_fetcher,
            )
            return {"ok": True, "asset": asset}
        except WebDistillInsufficientError as e:
            raise HTTPException(422, {
                "code": "WEB_INSUFFICIENT",
                "message": str(e),
                "blocked_urls": e.blocked_urls,
                "fallback": ["local_rag"],
            })
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/styles/sandbox")
    async def api_style_sandbox(body: dict = Body(...)):
        studio = S()
        card = studio.plan("style") if body.get("use_current_book") else body.get("card")
        try:
            res = await preview_style_sandbox(
                mgr.style_lib,
                studio.llm,
                scene_prompt=body.get("scene_prompt", ""),
                asset_id=body.get("asset_id"),
                card=card,
            )
            return {"ok": True, **res}
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/styles/mount")
    async def api_mount_style(body: dict = Body(...)):
        studio = S()
        asset_id = (body.get("asset_id") or "").strip()
        if not asset_id:
            raise HTTPException(400, "请指定要挂载的文风卡 asset_id")
        try:
            profile = await studio.mount_style(asset_id, blend=bool(body.get("blend", False)))
            return {"ok": True, "style": profile}
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/styles/export-current")
    async def api_export_current_style(body: dict = Body(default={})):
        studio = S()
        try:
            asset = await studio.export_style_asset(
                name=body.get("name", ""),
                tags=body.get("tags"),
            )
            return {"ok": True, "asset": asset}
        except ValueError as e:
            raise HTTPException(400, str(e))

    # ---------- 当前活跃项目状态与内嵌推进器 ----------
    @app.get("/api/state")
    def state():
        studio = S()
        db = studio.db
        bible = studio.plan("bible") or {}
        ingest_progress = {
            "source": db.get("ingest:source"),
            "chapters_loaded": bool(db.get("ingest:chapters_loaded")),
            "bible_done": bool(db.get("ingest:bible_done")),
            "extracted_upto": int(db.get("ingest:extracted_upto") or 0),
            "style_done": bool(db.get("ingest:style_done")),
            "outline_done": bool(db.get("ingest:outline_done")),
        }
        return {
            "project_id": mgr.active_id,
            "machine": dict(studio.machine()),
            "book_title": bible.get("title") or studio.home.name,
            "n_chapters": studio.n,
            "spent_chars": studio.llm.spent(),
            "paused": bool(db.get("paused")),
            "gate_mode": "auto" if studio.is_auto() else "gated",   # 旧字段，兼容老前端
            "preset": studio.gate_policy()["preset"],
            "gates": studio.gate_policy()["gates"],
            "onboard": db.get("onboard"),
            "ingest_progress": ingest_progress,
            "runner": mgr.runner_info(),
            "tasks": rows(db.q("SELECT id, kind, payload, preview, status, result, created_at FROM tasks "
                               "ORDER BY id DESC LIMIT 20")),
        }

    @app.get("/api/onboard")
    def get_onboard_bundle():
        studio = S()
        onboard = studio.db.get("onboard")
        if not onboard:
            return {"onboard": None}
        K = int(onboard.get("written_ch") or 0)
        return {
            "onboard": onboard,
            "approved": bool(studio.db.get("onboard_approved")),
            "bible": studio.plan("bible"),
            "style": studio.plan("style"),
            "outline": studio.plan("outline"),
            "cutoff": cutoff_snapshot(studio, K) if K > 0 else None,
        }

    def drive(studio, *, mode="until_gate", stop_states=(), label=None) -> dict:
        """在后台推进状态机：mode='one' 只走一步；'until_gate' 一直走到下一个停住的审批点（或 stop_states）。"""
        pid = mgr.active_id
        stop_states = set(stop_states or ())

        async def _run():
            await studio.run_tasks()
            if mode == "one":
                await studio.step()
                return
            for _ in range(200):
                if studio.db.get("paused"):
                    break
                before = studio.machine()["state"]
                after = await studio.step()
                if after in stop_states:
                    break
                if after in WAITING and after == before:
                    break

        started = mgr.launch_background(pid, _run, label=label or f"正在执行状态机 ({studio.machine()['state']})…")
        return {"ok": True, "started": started, "runner": mgr.runner_info(pid)}

    def resume_if_unpaused(studio, was_paused: bool) -> bool:
        """暂停 → 继续时重新拉起推进器：暂停打断的是一串连续步骤，API 下没有常驻 worker 会自己接着跑。
        停在审批点且还不能放行（等作者）或已经写完时不拉起。"""
        if not was_paused or studio.db.get("paused"):
            return False
        m = studio.machine()
        if m["state"] in WAITING and not studio._can_leave(m):
            return False
        return drive(studio, label="已继续，正在推进…")["started"]

    @app.post("/api/runner/step")
    async def runner_step(body: dict = Body(default={})):
        """内嵌协程推进器：支持单步推进（如只生成细纲或只写初稿）或连续推进到下一个停机审批点。"""
        return drive(S(), mode=body.get("mode", "until_gate"), stop_states=body.get("stop_states"))

    @app.post("/api/mode")
    async def set_mode(body: dict = Body(...)):
        """切换写作模式（D31、D32）。preset ∈ collab / autopilot（batch 只给 CLI 和评测）；
        旧前端的 gate_mode auto|gated 映射到 autopilot|collab。切换不打断正在跑的步骤；
        如果切完以后当前停着的审批点已经可以放行（例如在 AWAIT_PLAN 切到自动值守），顺手唤醒 runner。"""
        studio = S()
        db = studio.db
        was_paused = bool(db.get("paused"))
        if "paused" in body:
            db.put("paused", bool(body["paused"]))
        preset = body.get("preset")
        if preset is None and body.get("gate_mode") in ("auto", "gated"):
            preset = "autopilot" if body["gate_mode"] == "auto" else "collab"
        woke = False
        if preset is not None:
            try:
                studio.set_mode(preset)
            except ValueError as e:
                raise HTTPException(400, str(e))
            m = studio.machine()
            if not db.get("paused") and m["state"] in WAITING and studio._can_leave(m):
                woke = drive(studio, label="写作模式已切换，正在推进…")["started"]
        woke = resume_if_unpaused(studio, was_paused) or woke
        return {"ok": True, "paused": bool(db.get("paused")), "preset": studio.gate_policy()["preset"],
                "gate_mode": "auto" if studio.is_auto() else "gated", "woke": woke}

    @app.get("/api/gates")
    def gate_info():
        """当前审批点与待审内容：前端据此决定展示哪个审批面板，而不是自己单步模拟。"""
        studio = S()
        db = studio.db
        m = dict(studio.machine())
        pol = studio.gate_policy()
        pending = None
        if m["state"] == "AWAIT_PLAN":
            pending = {"plan": studio.plan("ch_plan", m["ch"])}
        elif m["state"] == "AWAIT_CANON":
            pending = {"deltas": rows(studio.pending_canon()),
                       "summary": (db.one("SELECT summary FROM chapters WHERE ch = ?", m["ch"]) or {"summary": None})["summary"]}
        elif m["state"] == "AWAIT_HUMAN":
            pending = {"reason": db.get(f"human_reason:{m['ch']}:{m['version']}")}
        return {"machine": m, "gate": gates.GATE_OF.get(m["state"]), "preset": pol["preset"], "gates": pol["gates"],
                "ui_presets": list(gates.UI_PRESETS), "reject_reasons": list(gates.REJECT_REASONS),
                "pending": pending,
                "recent": rows(db.q("SELECT * FROM approvals ORDER BY id DESC LIMIT 20"))}

    @app.post("/api/gates/plan/approve")
    async def gate_plan_approve(body: dict = Body(default={})):
        """批准本章细纲（可带作者改过的版本），然后推进到下一个审批点。"""
        studio = S()
        m = studio.machine()
        if m["state"] != "AWAIT_PLAN":
            raise HTTPException(409, f"当前状态是 {m['state']}，不在等待批准细纲")
        plan_body = body.get("plan")
        with studio.db.tx():
            if plan_body is not None:
                if not isinstance(plan_body, dict):
                    raise HTTPException(400, "plan 格式不合法")
                studio._save_plan("ch_plan", m["ch"], plan_body, approved=0)
            studio.approve("plan")
        return drive(studio, stop_states=body.get("stop_states"), label=f"细纲已批准，正在写第 {m['ch']} 章…")

    @app.post("/api/gates/plan/regenerate")
    async def gate_plan_regenerate(body: dict = Body(default={})):
        studio = S()
        try:
            studio.replan(body.get("feedback", ""), body.get("beat_notes"))
        except ValueError as e:
            raise HTTPException(409, str(e))
        return drive(studio, label="正在重新生成细纲…")

    @app.post("/api/gates/canon/commit")
    async def gate_canon_commit(body: dict = Body(default={})):
        """回灌核准（D35）：rejections = [{delta_id, reason}]，取消勾选必须给理由。"""
        studio = S()
        try:
            n = studio.commit_canon(body.get("rejections") or [])
        except ValueError as e:
            raise HTTPException(400, str(e))
        out = drive(studio, stop_states=body.get("stop_states"), label="设定已回灌，正在推进下一章…")
        return {**out, "rejected": n}

    @app.get("/api/plans/{kind}")
    def get_plan(kind: str, ch: int = Query(0)):
        db = S().db
        row = db.one("SELECT body, approved FROM plans WHERE kind = ? AND ch = ?", kind, ch)
        if not row:
            return {"kind": kind, "ch": ch, "body": None, "approved": False,
                    "annotations": db.get(f"plan_notes:{kind}:{ch}") or {}}
        return {
            "kind": kind,
            "ch": ch,
            "body": json.loads(row["body"]),
            "approved": bool(row["approved"]),
            "annotations": db.get(f"plan_notes:{kind}:{ch}") or {},
        }

    @app.post("/api/plans/ch_plan/{ch}/save")
    def save_ch_plan(ch: int, body: dict = Body(...)):
        studio = S()
        plan_body = body.get("plan")
        if not isinstance(plan_body, dict):
            raise HTTPException(400, "plan 格式不合法")
        studio._save_plan("ch_plan", ch, plan_body, approved=int(bool(body.get("approved", True))))
        return {"ok": True}

    @app.post("/api/plans/{kind}/annotations")
    def save_plan_annotations(kind: str, body: dict = Body(...)):
        ch = int(body.get("ch", 0))
        S().db.put(f"plan_notes:{kind}:{ch}", body.get("annotations") or {})
        return {"ok": True}

    @app.get("/api/snapshot")
    def get_snapshot():
        """前端 Live 模式的唯一数据来源：整本书的状态一次读出（正文按版本另取，见 /api/versions/{vid}）。"""
        return snapshot(S())

    @app.get("/api/chapters")
    def chapters_index():
        return chapter_list(S())

    @app.get("/api/chapters/{ch}")
    def chapter(ch: int):
        studio = S()
        return {"versions": rows(studio.db.q("SELECT * FROM versions WHERE ch = ? ORDER BY id", ch)),
                "current": studio.chapters.current(ch),
                "plan": studio.plan("ch_plan", ch)}

    @app.get("/api/versions/{vid}")
    def version(vid: int):
        studio = S()
        db, canon, chapters = studio.db, studio.canon, studio.chapters
        ver = chapters.version(vid)
        if not ver:
            raise HTTPException(404)
        raw_issues = rows(db.q("SELECT * FROM issues WHERE version = ? ORDER BY id", vid))
        enriched_issues = []
        for it in raw_issues:
            ops = json.loads(it.get("canon_ops") or "[]")
            fids = json.loads(it.get("fact_ids") or "[]")
            facts_info = []
            for fid in fids:
                f = canon.fact(fid)
                if f:
                    d = canon.delta(fid)
                    facts_info.append({
                        **dict(f),
                        "text": canon.describe(f, ver["ch"]),
                        "quote": d["quote"] if d else None,
                        "pid": d["pid"] if d else None,
                        "source_ch": d["ch"] if d else f["from_ch"],
                        "source": d["source"] if d else None,
                    })
            enriched_issues.append({
                **it,
                "pids": json.loads(it.get("pids") or "[]"),
                "fact_ids": fids,
                "canon_ops": ops,
                "canon_ops_desc": [describe_canon_op(studio, op) for op in ops],
                "facts": facts_info,
            })
        pack_log = db.one("SELECT data FROM log WHERE kind = 'context_pack' ORDER BY id DESC LIMIT 1")
        pack_sections = []
        if pack_log:
            pdata = json.loads(pack_log["data"])
            if pdata.get("version") == vid or pdata.get("ch") == ver["ch"]:
                pack_sections = pdata.get("sections") or []
        return {
            "meta": dict(ver),
            "paragraphs": rows(chapters.paragraphs(vid)),
            "scenes": chapters.scenes(vid),
            "issues": enriched_issues,
            "extraction": db.get(f"extraction:{vid}"),
            "deltas": rows(db.q("SELECT * FROM deltas WHERE version = ? ORDER BY id", vid)),
            "context_pack": pack_sections,
        }

    @app.get("/api/diff")
    def diff(a: int, b: int):
        return S().chapters.diff(a, b)

    @app.post("/api/issues/{iid}/ruling")
    def ruling(iid: int, body: dict = Body(...)):
        try:
            S().rule(iid, body["ruling"], body.get("note", ""))
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.post("/api/issues/{iid}/instruct")
    def instruct(iid: int, body: dict = Body(...)):
        try:
            S().instruct(iid, body["proposal"], action=body.get("action", "patch"))
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.post("/api/issues/{iid}/repropose")
    async def repropose(iid: int, body: dict = Body(...)):
        try:
            return await repropose_issue(S(), iid, body["feedback"])
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/review/apply")
    async def review_apply(body: dict = Body(...)):   # async：launch_background 要在事件循环里 create_task
        studio = S()
        try:
            overall = studio.apply_review_decisions(body["decisions"])
        except ValueError as e:
            raise HTTPException(400, str(e))
        if body.get("auto_advance", True):
            mgr.launch_background(mgr.active_id, lambda: studio.run_until_blocked(max_steps=10), label="正在执行审校修订与复检…")
        return {"decision": overall}

    @app.post("/api/plans/{kind}/revise")
    async def revise_plan(kind: str, body: dict = Body(...)):
        studio = S()
        try:
            if kind == "bible":
                return await studio.revise_bible(body["feedback"])
            if kind == "outline":
                return await studio.revise_outline(body["feedback"])
            if kind == "style":
                from .style import revise_style
                return await revise_style(studio, body["feedback"])
            if kind == "onboard":
                updated = await studio.revise_onboard(body["feedback"])
                return {
                    "updated": updated,
                    "bible": studio.plan("bible"),
                    "style": studio.plan("style"),
                    "outline": studio.plan("outline"),
                }
            raise HTTPException(404)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/import")
    async def import_project_api(body: dict = Body(...)):
        try:
            return await S().import_project(
                manuscript=body.get("manuscript"),
                outline_doc=body.get("outline"),
                prompt=body.get("prompt", ""),
                total_chapters=body.get("total_chapters"),
                style_asset_id=body.get("style_asset_id"),
                blend_style=bool(body.get("blend_style", True)),
            )
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/approve/{kind}")
    async def approve(kind: str, body: dict = Body(default={})):
        studio = S()
        try:
            studio.approve(kind)
        except ValueError as e:
            raise HTTPException(400, str(e))
        if body.get("auto_advance", False):
            mgr.launch_background(mgr.active_id, lambda: studio.step(), label=f"已批准 {kind}，正在推进下一步…")
        return {"ok": True}

    @app.post("/api/decide")
    async def decide(body: dict = Body(...)):
        studio = S()
        try:
            studio.decide(body["decision"])
        except ValueError as e:
            raise HTTPException(400, str(e))
        if body.get("auto_advance", False):
            mgr.launch_background(mgr.active_id, lambda: studio.run_until_blocked(max_steps=10), label="正在推进章节定稿…")
        return {"ok": True}

    @app.post("/api/chapters/{ch}/edit")
    async def edit(ch: int, body: dict = Body(...)):
        return {"version": await S().edit(ch, body["patches"])}

    @app.post("/api/export")
    def export_novel(body: dict = Body(default={})):
        studio = S()
        fmt = body.get("format", "md")
        split = bool(body.get("split", False))
        include_draft = bool(body.get("include_draft", True))
        try:
            info = studio.export(fmt=fmt, split=split, include_draft=include_draft)
        except ValueError as e:
            raise HTTPException(400, str(e))
        out_path = Path(info["path"])
        content = out_path.read_text(encoding="utf-8") if out_path.is_file() else ""
        return {
            "ok": True,
            "path": str(out_path),
            "filename": out_path.name if out_path.is_file() else f"{studio.home.name}.{fmt}",
            "files": info["files"],
            "chapters": info["chapters"],
            "chars": info["chars"],
            "format": fmt,
            "content": content,
        }

    @app.get("/api/entities")
    def entities():
        return [{**dict(r), "aliases": json.loads(r["aliases"] or "[]")}
                for r in S().db.q("SELECT * FROM entities ORDER BY kind, tier, id")]

    @app.get("/api/canon/overview")
    def canon_overview(upto_ch: int | None = Query(None)):
        studio = S()
        db, canon, chapters = studio.db, studio.canon, studio.chapters
        finals = chapters.finals()
        max_ch = finals[-1] if finals else 0
        seq = canon.seq_fn()
        # 默认看故事时间线终点的状态：最后写的可能是前传，章号最大不等于故事最靠后（D36）
        story_last = max(finals, key=seq) if finals else 0
        target_ch = story_last if upto_ch is None else upto_ch
        cur = seq(target_ch)
        ents = [{**dict(r), "aliases": json.loads(r["aliases"] or "[]")}
                for r in db.q("SELECT * FROM entities ORDER BY kind, tier, id")]
        active_facts = []
        for f in canon.state_after(target_ch):
            d = canon.delta(f["id"])
            active_facts.append({
                **dict(f),
                "text": canon.describe(f, target_ch),
                "quote": d["quote"] if d else None,
                "pid": d["pid"] if d else None,
                "source": d["source"] if d else None,
            })
        t_status = list(canon.thread_status(target_ch).values())
        t_events = rows(sorted((e for e in db.q("SELECT * FROM thread_events ORDER BY id") if seq(e["ch"]) <= cur),
                               key=lambda e: seq(e["ch"])))
        notes_list = rows(sorted(
            (n for n in db.q("SELECT n.* FROM notes n JOIN chapters c ON c.ch = n.ch AND c.current = n.version "
                             "WHERE c.final = 1 ORDER BY n.id DESC") if seq(n["ch"]) <= cur),
            key=lambda n: seq(n["ch"]), reverse=True)[:100])
        return {
            "upto_ch": target_ch,
            "max_final_ch": max_ch,
            "entities": ents,
            "realms": canon.realms(),
            "rules": rows(canon.rules()),
            "facts": active_facts,
            "threads": t_status,
            "thread_events": t_events,
            "notes": notes_list,
            "arcs": rows(db.q("SELECT * FROM arcs ORDER BY start_ch")),
        }

    @app.post("/api/chapters/{ch}/review")
    def post_review(ch: int):
        """事后补审（D34）：标记这一章自动放行的结果作者已看过。"""
        try:
            return {"ok": True, **S().post_review(ch)}
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/chapters/{ch}/extraction/curate")
    def curate_extraction(ch: int, body: dict = Body(...)):
        studio = S()
        db, canon = studio.db, studio.canon
        with db.tx():
            for eid in body.get("approve_entities", []):
                db.x("UPDATE entities SET status = 'active' WHERE id = ?", eid)
            for eid in body.get("reject_entities", []):
                db.x("DELETE FROM entities WHERE id = ? AND status = 'proposed'", eid)
            reason = body.get("reason", "author_curate")
            for did in body.get("void_deltas", []):
                canon.void(int(did), reason)
                if reason in gates.REJECT_REASONS:   # 事后补审时取消的抽取，同样记成人工标注（D35）
                    db.x("UPDATE deltas SET rejected_by = 'human', reject_reason = ? WHERE id = ? AND source = 'extract'",
                         reason, int(did))
            canon.replay()
        return {"ok": True}

    # ---------- 多部连载（D37、D41、D42） ----------
    @app.get("/api/books")
    def books():
        return book_list(S())

    @app.post("/api/books/start")
    async def start_book(body: dict = Body(...)):
        """新开一部：上一部写完、book 级线索处理完之后才行；成功后推进到这一部的粗纲审批点。"""
        studio = S()
        try:
            bid = studio.start_book(body.get("title", ""), int(body.get("n_chapters") or 0),
                                    before=body.get("before"), after=body.get("after"),
                                    continuity_mode=body.get("continuity_mode", "sequential"),
                                    brief=body.get("brief", ""))
        except (ValueError, KeyError) as e:
            raise HTTPException(400, str(e))
        return {**drive(studio, label="正在规划新一部的粗纲…"), "book_id": bid}

    @app.post("/api/books/{bid}/cast")
    def add_cast(bid: str, body: dict = Body(...)):
        """写到一半要加回别部的配角（D37）。"""
        try:
            h.add_cast(S().db, bid, body.get("entity_ids") or [])
        except KeyError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.post("/api/threads/{tid}/close")
    def close_thread(tid: str, body: dict = Body(default={})):
        try:
            S().close_thread(tid, body.get("note", ""))
        except ValueError as e:
            raise HTTPException(404, str(e))
        return {"ok": True}

    @app.post("/api/threads/{tid}/promote")
    def promote_thread(tid: str, body: dict = Body(default={})):
        try:
            S().promote_thread(tid, body.get("payoff_book"))
        except ValueError as e:
            raise HTTPException(404, str(e))
        return {"ok": True}

    @app.get("/api/entities/{eid}/timeline")
    def timeline(eid: str):
        canon = S().canon
        out = []
        for f in canon.timeline(eid):
            d = canon.delta(f["id"])
            out.append({**dict(f), "text": canon.describe(f), "quote": d["quote"] if d else None,
                        "pid": d["pid"] if d else None, "source": d["source"] if d else None})
        return out

    @app.post("/api/command")
    async def command(body: dict = Body(...)):
        studio = S()
        was_paused = bool(studio.db.get("paused"))
        out = await Router(studio).handle(body["text"])
        resume_if_unpaused(studio, was_paused)   # 在副驾里说「继续」和点按钮一样要拉起推进器
        return out

    @app.post("/api/tasks/{tid}/confirm")
    async def confirm(tid: int):
        studio = S()
        Router(studio).confirm(tid)
        mgr.launch_background(mgr.active_id, lambda: studio.run_tasks(), label=f"正在执行任务 #{tid}…")
        return {"ok": True}

    @app.post("/api/tasks/{tid}/cancel")
    def cancel(tid: int):
        Router(S()).cancel(tid)
        return {"ok": True}

    @app.get("/api/tasks/{tid}")
    def task(tid: int):
        t = S().db.one("SELECT * FROM tasks WHERE id = ?", tid)
        if not t:
            raise HTTPException(404)
        return {**dict(t), "result": json.loads(t["result"]) if t["result"] and t["status"] == "done" else t["result"]}

    @app.post("/api/impact/sweep")
    async def impact_sweep(body: dict = Body(...)):
        studio = S()
        tid = Router(studio).queue_sweep(body["from_ch"], body["decisions"])
        mgr.launch_background(mgr.active_id, lambda: studio.run_tasks(), label="正在执行跨章单向扫描修复…")
        return {"task_id": tid}

    @app.get("/api/events")
    async def events():
        """SSE：实时推送当前活跃书籍状态机变化与后台协程运行状态。"""
        async def gen():
            last = None
            while True:
                studio = S()
                m = dict(studio.machine())
                m.pop("heartbeat", None)
                payload = {"project_id": mgr.active_id, "machine": m, "runner": mgr.runner_info()}
                if payload != last:
                    last = payload
                    yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                await asyncio.sleep(0.8)
        return StreamingResponse(gen(), media_type="text/event-stream")

    return app


def _default_app() -> FastAPI:
    from dotenv import load_dotenv
    load_dotenv()
    ns_root = os.environ.get("NS_ROOT")
    ns_home = os.environ.get("NS_HOME")
    if ns_root:
        return create_app(WorkspaceManager(root=Path(ns_root)))
    if ns_home:
        hp = Path(ns_home)
        mgr = WorkspaceManager(root=hp.parent)
        mgr.select(hp.name)
        return create_app(mgr)
    default_d = Path("D:/novels")
    return create_app(WorkspaceManager(root=default_d if default_d.exists() else Path("novels")))


app = _default_app()
