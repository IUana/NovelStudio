/**
 * Live 模式：把后端 /api/snapshot（整本书的状态）+ 当前章的 /api/versions/{vid}（正文）映射成 store 的 BookSnapshot。
 * 演示书和 Live 书走同一个 BookSnapshot 形状，切书、连接、刷新都只经过 store 里的 applySnapshot 一处。
 * 这里只做形状转换，不做任何推演：canon、问题单、正文一律以后端为准（DESIGN.md §10）。
 */
import type { BookSnapshot, StyleProfile } from "@/store/useStudioStore";
import type {
  BiblePlan,
  CenterDocView,
  ChapterMeta,
  Entity,
  ExtractionResult,
  ImpactAffectedChapter,
  LiveSnapshot,
  OnboardInfo,
  Paragraph,
  PipelineStage,
  ReviewIssue,
  StyleSourceKind,
  VersionBundle,
} from "@/types/studio";
import { entityLabel, seqOf } from "@/lib/canonEngine";

export function buildDefaultCanonChecks(ext: ExtractionResult | null): Record<string, boolean> {
  const checks: Record<string, boolean> = {};
  if (!ext) return checks;
  ext.deltas.forEach((_, idx) => (checks[`delta-${idx}`] = true));
  ext.threads.forEach((_, idx) => (checks[`thread-${idx}`] = true));
  ext.new_entities.forEach((_, idx) => (checks[`ent-${idx}`] = true));
  ext.new_aliases.forEach((_, idx) => (checks[`alias-${idx}`] = true));
  ext.notes.forEach((_, idx) => (checks[`note-${idx}`] = true));
  return checks;
}

/** 还开着、需要作者表态的问题默认「采纳」，和演示书的初始化一致 */
export function defaultIssueChoices(issues: ReviewIssue[]): Record<number, "approve" | "alt" | "ignore"> {
  const out: Record<number, "approve" | "alt" | "ignore"> = {};
  for (const iss of issues) {
    if (iss.status === "open" && iss.action !== "drop" && iss.action !== "none") out[iss.id] = "approve";
  }
  return out;
}

const EMPTY_STYLE: StyleProfile = {
  pov: "（尚未设定文风）",
  quoteStyle: "“……”",
  avgParaChars: 0,
  shortParaRatio: 0,
  dialogueRatio: 0,
  narrativeVoice: "",
  pacingHabit: "",
  bannedWords: [],
  characterVoices: [],
  exemplars: [],
};

/** 后端的文风档案（snake_case，见 novelstudio/style.py）→ 前端 StyleProfile */
export function styleFromBackend(
  st: Record<string, unknown> | null,
  entities: Entity[],
  fallbackName?: string
): StyleProfile {
  if (!st) return { ...EMPTY_STYLE };
  const m = (st.metrics || {}) as Record<string, unknown>;
  return {
    assetId: (st.asset_id as string) || null,
    assetName: (st.asset_name as string) || fallbackName || "本书文风",
    sourceKind: (st.source_kind as StyleSourceKind) || "preset",
    ragEnabled: Boolean(st.rag_enabled),
    pov: m.pov === "first" ? "第一人称「我」主视角叙事" : "第三人称视角叙事（严禁引号外出现「我」）",
    quoteStyle: m.quote_style === "「」" ? "「……」" : "“……”",
    avgParaChars: Number(m.avg_para_chars || 68),
    shortParaRatio: Number(m.short_para_ratio || 0.35),
    dialogueRatio: Number(m.dialogue_ratio || 0.35),
    narrativeVoice: String(st.narrative_voice || ""),
    pacingHabit: String(st.pacing_habit || ""),
    structuralCraft: String(st.structural_craft || ""),
    dialogueArchetypes: String(st.dialogue_archetypes || ""),
    bannedWords: (st.banned_words as string[]) || [],
    characterVoices: ((st.character_voices as Array<{ entity: string; voice: string }>) || []).map((v) => ({
      entity: v.entity,
      name: entityLabel(entities, v.entity),
      voice: v.voice,
    })),
    exemplars: ((st.exemplars as Array<{ ch?: number; kind: string; text: string }>) || []).map((e) => ({
      ch: e.ch || 0,
      kind: e.kind,
      text: e.text,
    })),
  };
}

/** 状态机状态 → 前端流水线阶段（顶部进度条、右侧面板据此切换） */
export function stageFromMachine(state: string): PipelineStage {
  // CHECK：初稿写好、还没审校。「AI 起稿」只推进一步，停下来的地方就是 CHECK，界面上仍是写稿这一步
  if (state === "DRAFT" || state === "CHECK") return "draft";
  if (["REVISE", "AWAIT_HUMAN"].includes(state)) return "review";
  if (["FINALIZE", "EXTRACT", "AWAIT_CANON", "NEXT", "DONE"].includes(state)) return "canon";
  return "plan";   // IDEA / AWAIT_BIBLE / OUTLINE / AWAIT_OUTLINE / AWAIT_ONBOARD / CH_PLAN / AWAIT_PLAN
}

/** 设定集、粗纲、接管阶段停在对应的文档上；其余停在章节画布 */
export function viewFromMachine(state: string): CenterDocView {
  if (state === "IDEA" || state === "AWAIT_BIBLE") return "bible";
  if (state === "OUTLINE" || state === "AWAIT_OUTLINE") return "outline";
  if (state === "AWAIT_ONBOARD") return "onboard";
  return "chapter";
}

/** 后端接管信息 → 接管审阅页。「刚按意见更新了哪几块」是界面状态（修订接口的返回），刷新时沿用上一次的 */
function onboardFromSnapshot(snap: LiveSnapshot, prev?: OnboardInfo | null): OnboardInfo | null {
  const o = snap.onboard;
  if (!o) return null;
  return {
    mode: o.mode,
    writtenCh: o.written_ch,
    startCh: o.start_ch,
    nChapters: o.n_chapters,
    prompt: o.prompt || "",
    approved: o.approved,
    lastUpdatedTargets: o.approved ? [] : prev?.lastUpdatedTargets ?? [],
    styleAssetId: o.style_asset_id ?? null,
    blendStyle: !!o.blend_style,
  };
}

/**
 * 界面上「状态机正在处理的那一章」。一般就是 machine.ch；但新开一部时状态机停在 OUTLINE / AWAIT_OUTLINE，
 * 记的章号是上一部的最后一章（first_ch - 1，后端靠它把粗纲留痕归到新一部），作者此刻审的却是新一部，
 * 所以界面跟到新一部的第一章——否则右栏还停在上一部最后一章的细纲卡上。
 * 「跟着状态机走」的判断（默认打开哪章、刷新时要不要跟、是不是在看状态机那一章）都用它，不直接比 machine.ch。
 */
export function machineChapter(snap: LiveSnapshot): number {
  const m = snap.machine;
  if (m.state === "OUTLINE" || m.state === "AWAIT_OUTLINE") {
    const book = snap.books.find((b) => b.active);
    if (book && book.first_ch > m.ch) return book.first_ch;
  }
  return m.ch;
}

/** 默认打开状态机正在处理的章；还没开始写（ch = 0）就打开第 1 章 */
export function activeChapterOf(snap: LiveSnapshot): number {
  const chs = snap.chapters.map((c) => c.ch);
  const mc = machineChapter(snap);
  return chs.includes(mc) ? mc : chs[0] ?? 1;
}

/** 第 ch 章该显示哪个版本：状态机正在处理它时显示在途版本（草稿 / 修订稿），否则显示当前定稿 */
export function versionFor(snap: LiveSnapshot, ch: number): number | null {
  if (snap.machine.ch === ch && snap.machine.version) return snap.machine.version;
  return snap.chapters.find((c) => c.ch === ch)?.current ?? null;
}

/** 已定稿章节里故事顺序最靠后的一章：知识面板默认看「故事时间线终点」的状态（D36） */
function storyLastFinal(snap: LiveSnapshot): number {
  const finals = snap.chapters.filter((c) => c.final).map((c) => c.ch);
  if (!finals.length) return 0;
  return finals.reduce((a, b) => (seqOf(b, snap.seq) > seqOf(a, snap.seq) ? b : a));
}

const EMPTY_BIBLE: BiblePlan = { title: "", premise: "", realms: [], entities: [], initial: [], threads: [] };

export function canvasFromBundle(bundle: VersionBundle | null) {
  return {
    baseParagraphs: bundle ? bundle.paragraphs : [],
    workingParagraphs: bundle ? bundle.paragraphs : [],
    activeIssues: bundle ? bundle.issues : [],
    issueChoices: defaultIssueChoices(bundle ? bundle.issues : []),
    activeExtraction: bundle ? bundle.extraction : null,
    canonCheckedKeys: buildDefaultCanonChecks(bundle ? bundle.extraction : null),
    activeContextPack: bundle ? bundle.context_pack : [],
    activeVersionLabel: bundle ? `v${bundle.meta.id}（${bundle.meta.actor || "?"}）` : "尚未起稿",
  };
}

/**
 * prev：同一本 Live 书上一次的快照（刷新时传），保留纯界面状态（钉住的实体、知识面板游标、已拉过的版本）。
 */
export function liveBookSnapshot(
  projectId: string,
  snap: LiveSnapshot,
  ch: number,
  bundle: VersionBundle | null,
  prev?: BookSnapshot | null
): BookSnapshot {
  const chMeta = snap.chapters.find((c) => c.ch === ch);
  const versionsMap = { ...(prev?.versionsMap || {}) };
  if (bundle) versionsMap[String(bundle.meta.id)] = bundle;
  const finals = snap.chapters.filter((c) => c.final).map((c) => c.ch);
  return {
    id: projectId,
    bookTitle: snap.book_title,
    genreTag: "本地库 · Live",
    nChapters: Math.max(snap.n_chapters, snap.chapters.length),
    activeCh: ch,
    machineState: snap.machine.state,
    machineNote: snap.machine.note ?? null,
    pipelineStage: stageFromMachine(snap.machine.state),
    manuscriptMode: "prose",
    centerView: prev?.centerView ?? viewFromMachine(snap.machine.state),
    spentChars: snap.telemetry.spent_chars,
    llmCalls: snap.telemetry.llm_calls,
    sessionsCount: snap.telemetry.sessions,
    onboardInfo: onboardFromSnapshot(snap, prev?.onboardInfo),
    bible: snap.bible ?? { ...EMPTY_BIBLE, title: snap.book_title },
    bibleApproved: snap.approved.bible,
    outline: snap.outline ?? { chapters: [] },
    outlineApproved: snap.approved.outline,
    styleProfile: styleFromBackend(snap.style, snap.entities),
    entities: snap.entities,
    worldRules: snap.world_rules,
    threads: snap.threads,
    threadEvents: snap.thread_events,
    deltas: snap.deltas,
    facts: snap.facts,
    notes: snap.notes,
    chapters: snap.chapters,
    versionsMap,
    activeScenes: bundle ? bundle.scenes : chMeta?.plan?.scenes || [],
    beatAnnotations: prev?.beatAnnotations ?? {},
    canonCommittedChs: finals,
    pinnedEntityIds: prev?.pinnedEntityIds ?? [],
    knowledgeSliderCh: prev?.knowledgeSliderCh ?? storyLastFinal(snap),
    ...canvasFromBundle(bundle),
  };
}

/**
 * 本地改过的正文 → 后端 `/api/chapters/{ch}/edit` 的 patches（pid → 新文本），一次保存只发一次。
 * 后端只认已保存版本里的 pid（versions.patch）：文本为空串 = 删掉这一段，文本里有空行 = 拆成几段。
 * 所以本地新增的段落（新 pid）并到它前面那个已保存段落的文本里，用空行隔开；排在所有已保存段落前面的并到第一段。
 */
export function paragraphPatches(saved: Paragraph[], working: Paragraph[]): Record<string, string> {
  const savedPids = new Set(saved.map((p) => p.pid));
  const groups = new Map<string, string[]>();
  const leading: string[] = [];
  let anchor: string | null = null;
  for (const p of working) {
    if (savedPids.has(p.pid)) {
      anchor = p.pid;
      groups.set(p.pid, [p.text]);
    } else if (anchor) {
      groups.get(anchor)!.push(p.text);
    } else {
      leading.push(p.text);
    }
  }
  if (leading.length && saved.length) {
    const first = saved.find((p) => groups.has(p.pid))?.pid ?? saved[0].pid;
    groups.set(first, [...leading, ...(groups.get(first) || [])]);
  }
  const patches: Record<string, string> = {};
  for (const p of saved) {
    const parts = groups.get(p.pid);
    if (!parts) {
      patches[p.pid] = "";
      continue;
    }
    const text = parts.map((t) => t.trim()).filter(Boolean).join("\n\n");
    if (text !== p.text.trim()) patches[p.pid] = text;
  }
  return patches;
}

/** Live：当前这一章此刻能做哪一步。界面按钮和 store 动作都按它判断，不再看本地模拟的 pipelineStage */
export interface LiveGate {
  /** 正在看的是状态机正在处理的那一章 */
  atMachine: boolean;
  machineCh: number;
  state: string;
  /** 后台推进器在跑：这时候不接受会改状态的操作 */
  busy: boolean;
  canPlan: boolean;          // CH_PLAN：还没生成细纲
  canApprovePlan: boolean;   // AWAIT_PLAN：细纲待批准（也是唯一能改细纲的时候）
  canDraft: boolean;         // DRAFT：等起稿
  canCheck: boolean;         // CHECK：初稿已写好，等审校
  canReview: boolean;        // AWAIT_HUMAN：审校待拍板
  canCommitCanon: boolean;   // AWAIT_CANON：回灌待核准
  canNext: boolean;          // NEXT：这一章完成，等开下一章
}

export function liveGate(snap: LiveSnapshot | null, activeCh: number, running: boolean): LiveGate {
  const m = snap?.machine;
  const mc = snap ? machineChapter(snap) : 0;
  const at = !!m && mc === activeCh;
  const is = (st: string) => at && !running && m!.state === st;
  return {
    atMachine: at,
    machineCh: mc,
    state: m?.state ?? "",
    busy: running,
    canPlan: is("CH_PLAN"),
    canApprovePlan: is("AWAIT_PLAN"),
    canDraft: is("DRAFT"),
    canCheck: is("CHECK"),
    canReview: is("AWAIT_HUMAN"),
    canCommitCanon: is("AWAIT_CANON"),
    canNext: is("NEXT"),
  };
}

export interface ImpactRow {
  ch: number;
  version: number;
  issues: Array<{ message: string; quote?: string | null; pids?: string[] }>;
}

/** 后端影响扫描（impact.scan）的结果 → Router 面板的影响报告。修复用的 patch 要等执行 Sweep 时 Writer 才生成 */
/**
 * 回灌核准后推进器会一直跑到下一个人工审批点才停（后端 commit 后 drive 到 stop_states）。
 * 跑多远取决于策略表：经典 / 自动值守下细纲和回灌都自动放行，一次核准会连写后面好几章（真模型实测踩到过），
 * 所以按钮旁边要按当前策略说清楚，而不是写死「完成本章定稿」。
 */
export function afterCanonHint(gates: Record<string, string> | undefined, ch: number, lastCh: number): string {
  if (ch >= lastCh) return "本书写完";
  const next = ch + 1;
  if (!gates || gates.plan === "manual") return `接着生成第 ${next} 章细纲，停下等你批准`;
  if (gates.canon === "manual") return `接着自动写第 ${next} 章（细纲、正文、审校），到它的回灌审批点停下`;
  return `接着自动续写第 ${next} 章及之后各章，直到遇到要你拍板的问题或全书写完`;
}

/** 审批点名称（gates.py GATE_OF + 补审） */
export const GATE_LABEL: Record<string, string> = {
  bible: "设定集",
  outline: "粗纲",
  onboard: "接管",
  plan: "细纲",
  human: "审校拍板",
  canon: "回灌",
  review: "补审",
};

/** approvals.note 里的结构化代码（D33 的 human_reason、作者的拍板）→ 中文；其余原样显示，补审的长备注只放 tooltip */
export function approvalNoteLabel(note: string | null): string {
  if (!note) return "";
  const map: Record<string, string> = {
    not_decreasing: "问题数不降，带问题定稿",
    rounds_exhausted: "修订轮次用完，带问题定稿",
    editor_human: "Editor 判需作者决定",
    unresolved_human: "有未拍板问题",
    accept: "接受",
    revise: "要求修订",
    recheck: "改稿后重检",
  };
  if (map[note]) return map[note];
  return note.startsWith("补审") ? "" : note;
}

export function impactChapters(rows: ImpactRow[], chapters: ChapterMeta[]): ImpactAffectedChapter[] {
  return rows.map((r) => {
    const first = r.issues[0];
    return {
      ch: r.ch,
      title: chapters.find((c) => c.ch === r.ch)?.title || `第${r.ch}章`,
      version: r.version,
      pid: first?.pids?.[0] || "",
      quote: first?.quote || "",
      message: r.issues.map((i) => i.message).join("；"),
      proposedPatch: "（选「自动 Patch」时，执行 Sweep 才由 Writer 生成修改）",
      decision: "auto",
    };
  });
}
