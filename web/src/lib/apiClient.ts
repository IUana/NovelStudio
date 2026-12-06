// 回灌取消勾选 = 抽取误报（D35），必须选理由
export type CanonRejectReason = "extract_error" | "unimportant";

import type { LiveSnapshot, NewBookForm, StyleAssetItem, StyleSandboxResult, VersionBundle } from "@/types/studio";

const DEFAULT_API_BASE =
  process.env.NEXT_PUBLIC_STUDIO_API_URL || "http://127.0.0.1:8765";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public code?: string,
    public fallback?: string[],
    public blockedUrls?: string[]
  ) {
    super(message);
  }
}

export class StudioApiClient {
  constructor(public baseUrl: string = DEFAULT_API_BASE) {}

  private async req<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await fetch(`${this.baseUrl}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers || {}),
      },
    });
    if (!res.ok) {
      const raw = await res.text().catch(() => res.statusText);
      try {
        const parsed = JSON.parse(raw);
        const detail = parsed?.detail;
        if (detail && typeof detail === "object") {
          throw new ApiError(
            detail.message || `HTTP ${res.status}`,
            res.status,
            detail.code,
            detail.fallback,
            detail.blocked_urls
          );
        }
        if (typeof detail === "string") {
          throw new ApiError(detail, res.status);
        }
      } catch (e) {
        if (e instanceof ApiError) throw e;
      }
      throw new ApiError(raw || `HTTP ${res.status}`, res.status);
    }
    return res.json() as Promise<T>;
  }

  listProjects() {
    return this.req<{
      root: string;
      active_id: string;
      projects: Array<{
        id: string;
        path: string;
        title: string;
        premise: string;
        state: string;
        ch: number;
        n_chapters: number;
        finals_count: number;
        onboard: Record<string, unknown> | null;
        is_active: boolean;
      }>;
    }>("/api/projects");
  }

  selectProject(projectId: string) {
    return this.req<{ ok: boolean; active_id: string }>("/api/projects/select", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId }),
    });
  }

  createProject(payload: {
    title?: string;
    idea: string;
    n_chapters: number;
    style_asset_id?: string | null;
  }) {
    return this.req<{ ok: boolean; project_id: string }>("/api/projects/create", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  importProject(payload: {
    title?: string;
    manuscript_files?: Array<{ name: string; content: string }>;
    manuscript_text?: string;
    manuscript_path?: string;
    outline_text?: string;
    outline_path?: string;
    prompt?: string;
    total_chapters?: number;
    style_asset_id?: string | null;
    blend_style?: boolean;
  }) {
    return this.req<{ ok: boolean; project_id: string }>("/api/projects/import", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  listStyles() {
    return this.req<{
      assets: StyleAssetItem[];
      embed_configured: boolean;
      active_book_style: Record<string, unknown> | null;
    }>("/api/styles");
  }

  deleteStyleAsset(assetId: string) {
    return this.req<{ ok: boolean }>(`/api/styles/${encodeURIComponent(assetId)}`, {
      method: "DELETE",
    });
  }

  distillAuthorStyle(payload: {
    author: string;
    work?: string;
    extra_hint?: string;
    card_name?: string;
  }) {
    return this.req<{ ok: boolean; asset: StyleAssetItem }>("/api/styles/distill/author", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  distillLocalStyle(payload: {
    files?: Array<{ name: string; content: string; encoding?: "utf-8" | "base64" }>;
    source_path?: string;
    raw_text?: string;
    title?: string;
    extra_hint?: string;
    max_chunks?: number;
  }) {
    return this.req<{ ok: boolean; asset: StyleAssetItem }>("/api/styles/distill/local", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  distillWebStyle(payload: {
    query?: string;
    urls?: string[] | string;
    extra_hint?: string;
    card_name?: string;
  }) {
    return this.req<{ ok: boolean; asset: StyleAssetItem }>("/api/styles/distill/web", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  runStyleSandbox(payload: {
    scene_prompt: string;
    asset_id?: string;
    use_current_book?: boolean;
  }) {
    return this.req<{ ok: boolean } & StyleSandboxResult>("/api/styles/sandbox", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  mountStyleAsset(assetId: string, blend = false) {
    return this.req<{ ok: boolean; style: Record<string, unknown> }>("/api/styles/mount", {
      method: "POST",
      body: JSON.stringify({ asset_id: assetId, blend }),
    });
  }

  exportCurrentStyle(name = "") {
    return this.req<{ ok: boolean; asset: StyleAssetItem }>("/api/styles/export-current", {
      method: "POST",
      body: JSON.stringify({ name }),
    });
  }

  getState() {
    return this.req<{
      project_id: string;
      machine: { state: string; ch: number; round: number; version: number | null; note?: string | null };
      book_title: string;
      n_chapters: number;
      spent_chars: number;
      paused: boolean;
      gate_mode: "auto" | "gated";
      preset?: string;
      onboard: Record<string, unknown> | null;
      runner: { running: boolean; stage: string; error: string | null };
      tasks: Array<{ id: number; kind: string; preview: string; status: string }>;
    }>("/api/state");
  }

  /** Live 模式的唯一数据来源：整本书的状态（不含正文） */
  getSnapshot() {
    return this.req<LiveSnapshot>("/api/snapshot");
  }

  /** SSE：当前工程的状态机和后台推进器一有变化就推一条（后端每 0.8 秒比较一次，没变化不推） */
  openEvents() {
    return new EventSource(`${this.baseUrl}/api/events`);
  }

  /** 某个版本的正文、场景、问题单、抽取结果和 context pack */
  getVersion(vid: number) {
    return this.req<VersionBundle>(`/api/versions/${vid}`);
  }

  setMode(body: { preset?: "collab" | "autopilot"; gate_mode?: "auto" | "gated"; paused?: boolean }) {
    return this.req<{ ok: boolean; paused: boolean; preset: string; gate_mode: "auto" | "gated"; woke: boolean }>(
      "/api/mode",
      { method: "POST", body: JSON.stringify(body) }
    );
  }

  // ---------- 后端审批点（D30–D35）：前端只调这些接口，不再自己单步模拟 ----------
  /** 事后补审（D34）：标记一章自动放行的结果作者已看过；遗留的 open 问题记为已接受 */
  postReview(ch: number) {
    return this.req<{ ok: boolean; ch: number; version: number; gates: string[]; accepted: number }>(
      `/api/chapters/${ch}/review`,
      { method: "POST" }
    );
  }

  // ---------- 多部连载（D37、D41、D42） ----------
  /** 新开一部：上一部写完、book 级线索处理完才行；成功后后端推进到本部的粗纲审批点 */
  startBook(form: NewBookForm) {
    return this.req<{ book_id: string; started?: boolean }>("/api/books/start", {
      method: "POST",
      body: JSON.stringify(form),
    });
  }

  /** 部末处理没收的线索：收掉 */
  closeThread(tid: string, note = "") {
    return this.req<{ ok: boolean }>(`/api/threads/${encodeURIComponent(tid)}/close`, {
      method: "POST",
      body: JSON.stringify({ note }),
    });
  }

  /** 部末处理没收的线索：升级成跨部（series）线索，留给后面的部收 */
  promoteThread(tid: string, payoffBook: string | null = null) {
    return this.req<{ ok: boolean }>(`/api/threads/${encodeURIComponent(tid)}/promote`, {
      method: "POST",
      body: JSON.stringify({ payoff_book: payoffBook }),
    });
  }

  /** 写到一半给本部加回别部的配角 */
  addCast(bookId: string, entityIds: string[]) {
    return this.req<{ ok: boolean }>(`/api/books/${encodeURIComponent(bookId)}/cast`, {
      method: "POST",
      body: JSON.stringify({ entity_ids: entityIds }),
    });
  }

  getGates() {
    return this.req<{
      machine: { state: string; ch: number; version: number | null };
      gate: string | null;
      preset: string;
      gates: Record<string, string>;
      pending: {
        plan?: Record<string, unknown>;
        deltas?: Array<{ id: number; entity: string; slot: string; key: string; op: string; value: string | null; void: number }>;
        reason?: string | null;
      } | null;
    }>("/api/gates");
  }

  approveChPlan(plan?: Record<string, unknown>, stopStates: string[] = []) {
    return this.req<{ ok: boolean; started: boolean }>("/api/gates/plan/approve", {
      method: "POST",
      body: JSON.stringify({ plan, stop_states: stopStates }),
    });
  }

  /** 退回细纲重新生成；带意见 / 逐节拍批注时 Architect 会在被退回的那版上按意见改 */
  regenerateChPlan(feedback = "", beatNotes: Record<string, string> = {}) {
    return this.req<{ ok: boolean; started: boolean }>("/api/gates/plan/regenerate", {
      method: "POST",
      body: JSON.stringify({ feedback, beat_notes: beatNotes }),
    });
  }

  commitCanon(rejections: Array<{ delta_id: number; reason: CanonRejectReason }>) {
    return this.req<{ ok: boolean; started: boolean; rejected: number }>("/api/gates/canon/commit", {
      method: "POST",
      body: JSON.stringify({ rejections }),
    });
  }

  getOnboard() {
    return this.req<Record<string, unknown>>("/api/onboard");
  }

  runnerStep(mode: "one" | "until_gate" = "until_gate", stopStates: string[] = []) {
    return this.req<{ ok: boolean; started: boolean }>("/api/runner/step", {
      method: "POST",
      body: JSON.stringify({ mode, stop_states: stopStates }),
    });
  }

  exportBook(format: "md" | "txt" = "md", split = false, includeDraft = true) {
    return this.req<{
      ok: boolean;
      path: string;
      filename: string;
      files: number;
      chapters: number;
      chars: number;
      format: string;
      content: string;
    }>("/api/export", {
      method: "POST",
      body: JSON.stringify({ format, split, include_draft: includeDraft }),
    });
  }

  saveChapterPlan(ch: number, plan: Record<string, unknown>, approved = true) {
    return this.req<{ ok: boolean }>(`/api/plans/ch_plan/${ch}/save`, {
      method: "POST",
      body: JSON.stringify({ plan, approved }),
    });
  }

  revisePlan(kind: "bible" | "outline" | "style" | "onboard", feedback: string) {
    return this.req<Record<string, unknown>>(`/api/plans/${kind}/revise`, {
      method: "POST",
      body: JSON.stringify({ feedback }),
    });
  }

  approvePlan(kind: string, autoAdvance = false) {
    return this.req<{ ok: boolean }>(`/api/approve/${kind}`, {
      method: "POST",
      body: JSON.stringify({ auto_advance: autoAdvance }),
    });
  }

  sendCommand(text: string) {
    return this.req<{
      type: "answer" | "proposal" | "clarify" | "done";
      text?: string;
      question?: string;
      task_id?: number;
      preview?: string;
    }>("/api/command", {
      method: "POST",
      body: JSON.stringify({ text }),
    });
  }

  confirmTask(taskId: number) {
    return this.req<{ ok: boolean }>(`/api/tasks/${taskId}/confirm`, {
      method: "POST",
    });
  }

  cancelTask(taskId: number) {
    return this.req<{ ok: boolean }>(`/api/tasks/${taskId}/cancel`, {
      method: "POST",
    });
  }

  applyReview(decisions: Record<number, "approve" | "ignore">) {
    return this.req<{ decision: string }>("/api/review/apply", {
      method: "POST",
      body: JSON.stringify({ decisions }),
    });
  }

  ruleIssue(issueId: number, ruling: string, note = "") {
    return this.req<{ ok: boolean }>(`/api/issues/${issueId}/ruling`, {
      method: "POST",
      body: JSON.stringify({ ruling, note }),
    });
  }

  reproposeIssue(issueId: number, feedback: string) {
    return this.req<Record<string, unknown>>(`/api/issues/${issueId}/repropose`, {
      method: "POST",
      body: JSON.stringify({ feedback }),
    });
  }

  instructIssue(issueId: number, proposal: string, action: "patch" | "rewrite" = "patch") {
    return this.req<{ ok: boolean }>(`/api/issues/${issueId}/instruct`, {
      method: "POST",
      body: JSON.stringify({ proposal, action }),
    });
  }

  getTask(taskId: number) {
    return this.req<{ id: number; kind: string; status: string; result: unknown }>(`/api/tasks/${taskId}`);
  }

  impactSweep(fromCh: number, decisions: Record<number, "auto" | "manual" | "keep">) {
    return this.req<{ task_id: number }>("/api/impact/sweep", {
      method: "POST",
      body: JSON.stringify({ from_ch: fromCh, decisions }),
    });
  }

  editChapter(ch: number, patches: Record<string, string>) {
    return this.req<{ version: number }>(`/api/chapters/${ch}/edit`, {
      method: "POST",
      body: JSON.stringify({ patches }),
    });
  }
}

export const studioApi = new StudioApiClient();
