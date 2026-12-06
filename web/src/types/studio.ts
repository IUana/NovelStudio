export type EntityKind = "character" | "location" | "item" | "technique" | "faction";
export type EntityTier = "main" | "minor";
export type EntityStatus = "active" | "proposed";

export type SlotName =
  | "境界"
  | "位置"
  | "生死"
  | "目标"
  | "伤势"
  | "持有物"
  | "关系"
  | "已知信息";

export interface Entity {
  id: string;
  kind: EntityKind;
  name: string;
  aliases: string[];
  tier: EntityTier;
  first_ch: number;
  status: EntityStatus;
  /** Live：core = 全系列共享；book = 只属于 owner_id 那一部，别的部要显式引入（D37） */
  scope?: string;
  owner_id?: string | null;
}

export interface WorldRule {
  kind: string;
  key: string;
  value: string;
  rank: number;
}

export interface Thread {
  id: string;
  title: string;
  plant_ch: number;
  payoff_ch: number;
}

export interface ThreadEvent {
  id: number;
  thread: string;
  ch: number;
  version: number;
  kind: "plant" | "advance" | "resolve";
  quote: string;
}

export interface ThreadRuntimeStatus extends Thread {
  /** Live：线索属于哪一部、作用域（book / series）、计划在哪一部收、作者是否已判定收掉（D41） */
  book_id?: string;
  scope?: string;
  planned_payoff_book?: string | null;
  status?: string;
  planted: number | null;
  resolved: number | null;
  advanced: number[];
}

export interface Delta {
  id: number;
  ch: number;
  version: number | null;
  entity: string;
  slot: SlotName | string;
  key: string;
  op: "set" | "end";
  value: string | null;
  days: number | null;
  quote: string | null;
  pid: string | null;
  source: "bible" | "extract" | "ruling" | "manual" | string;
  void: number;
  void_reason?: string | null;
}

export interface Fact {
  id: number;
  entity: string;
  slot: string;
  key: string;
  value: string;
  days: number | null;
  from_ch: number;
  to_ch: number | null;
  end_delta?: number | null;
  text: string;
  quote: string | null;
  pid: string | null;
  source_ch: number;
  source: string | null;
  /** Live 模式才有：故事顺序上的区间，面板按它判断「第 N 章时是否生效」（D36） */
  from_seq?: number;
  to_seq?: number | null;
}

export interface NoteItem {
  id: number;
  ch: number;
  version: number;
  entity: string;
  text: string;
  quote: string | null;
}

export interface SceneItem {
  id: string;
  location: string;
  characters: string[];
}

export interface BeatThreadLink {
  thread: string;
  kind: "plant" | "advance" | "resolve";
}

export interface BeatItem {
  id: string;
  scene: string;
  text: string;
  threads?: BeatThreadLink[];
}

export interface ChapterPlan {
  story_day: number;
  scenes: SceneItem[];
  beats: BeatItem[];
}

export interface BiblePlan {
  title: string;
  premise: string;
  realms: string[];
  entities: Array<{
    id: string;
    kind: EntityKind;
    name: string;
    aliases?: string[];
    tier?: EntityTier;
  }>;
  initial: Array<{
    entity: string;
    slot: string;
    key?: string;
    value: string;
  }>;
  threads: Thread[];
  rules?: Array<{
    kind: string;
    key: string;
    value: string;
  }>;
}

export interface OutlineChapter {
  ch: number;
  title?: string;
  act?: string;
  summary: string;
}

export interface OutlinePlan {
  chapters: OutlineChapter[];
}

export interface Paragraph {
  seq: number;
  pid: string;
  scene: string | null;
  text: string;
}

export interface CanonOp {
  op: "set" | "end" | "void" | "thread";
  ch?: number;
  entity?: string;
  slot?: string;
  key?: string;
  value?: string;
  delta_id?: number;
  id?: string;
  title?: string;
  plant_ch?: number;
  payoff_ch?: number;
}

export type RulingKind =
  | "resolved_implicitly"
  | "intentional"
  | "detector_error"
  | "accept";

export interface ReviewIssue {
  id: number;
  ch: number;
  version: number;
  kind: "continuity" | "motivation" | "beat" | "plan_deviation" | "style" | "thread" | string;
  severity: "high" | "medium" | "low";
  action: "patch" | "rewrite" | "human" | "drop" | "none";
  edit_mode: "patch" | "rewrite" | "none" | "";
  pids: string[];
  fact_ids: number[];
  facts: Fact[];
  canon_ops: CanonOp[];
  canon_ops_desc: string[];
  quote: string | null;
  message: string;
  proposal: string | null;
  alt: string | null;
  status: "open" | "fixed" | "unresolved" | "ruled" | "accepted" | "dropped";
  ruling: string | null;
}

export interface ExtractedDeltaCandidate {
  entity: string;
  slot: string;
  key: string;
  op: "set" | "end";
  value?: string | null;
  days?: number | null;
  quote: string;
  pid?: string;
}

export interface ExtractionResult {
  deltas: ExtractedDeltaCandidate[];
  notes: Array<{ entity: string; text: string; quote: string; pid?: string }>;
  threads: Array<{ thread: string; kind: "plant" | "advance" | "resolve"; quote: string }>;
  new_entities: Array<{ id: string; kind: EntityKind; name: string; quote: string }>;
  new_aliases: Array<{ entity: string; alias: string; quote: string }>;
  rejected: Array<{ kind: string; item: Record<string, unknown>; why: string }>;
  story_day: number;
  summary: string;
}

export interface ContextPackSection {
  name: string;
  chars: number;
  truncated: boolean;
}

export interface VersionMeta {
  id: number;
  ch: number;
  parent: number | null;
  actor: string;
  reason: string;
  created_at: number;
}

export interface VersionBundle {
  meta: VersionMeta;
  paragraphs: Paragraph[];
  scenes: SceneItem[];
  issues: ReviewIssue[];
  extraction: ExtractionResult | null;
  context_pack: ContextPackSection[];
}

/** approvals 表的一行（D34）：一次离开审批点的留痕；gate = review 是作者事后补审 */
export interface ApprovalRow {
  gate: string;
  ch: number | null;
  version: number | null;
  by: "auto" | "human";
  preset: string;
  note: string | null;
  ts: number;
  /** 只有 book_approvals 带：这条设定集 / 粗纲 / 接管的审批属于哪一部 */
  book_id?: string | null;
}

/** /api/snapshot 的 books：一部（D42）。seq 是写作顺序，timeline_order 是故事时间轴上的位置 */
export interface BookInfo {
  id: string;
  title: string;
  seq: number;
  continuity_mode: "sequential" | "episodic" | string;
  timeline_order: number;
  status: string;
  first_ch: number;
  last_ch: number;
  active: boolean;
  brief: string;
  volumes: Array<{ id: string; book_id: string; title: string; seq: number; first_ch: number | null; last_ch: number | null }>;
  /** 本部显式引入的别部配角（D37） */
  cast: string[];
  /** 本部还没收的 book 级线索：部末必须收掉或升级成跨部（D41） */
  open_threads: ThreadRuntimeStatus[];
  /** 新开一部时 Architect 给的本部粗纲附加信息，和粗纲一起审批；第一部为 null */
  outline: { cast_import: string[]; threads: Array<{ id: string; title: string; scope: string }>; approved: boolean } | null;
}

export interface NewBookForm {
  title: string;
  n_chapters: number;
  continuity_mode: "sequential" | "episodic";
  /** 放在某部之前（前传）或之后，二选一；都不填 = 时间轴最后 */
  before?: string;
  after?: string;
  brief: string;
}

export interface ChapterMeta {
  ch: number;
  current: number | null;
  final: boolean;
  story_day: number | null;
  summary: string | null;
  title: string;
  act: string;
  outline_summary: string;
  plan: ChapterPlan | null;
  plan_approved: boolean;
  context_pack: ContextPackSection[];
  /** 以下只在 Live 模式下由 /api/snapshot 给出 */
  seq?: number;
  versions?: VersionMeta[];
  book_id?: string;
  volume_id?: string;
  auto_gates?: string[];
  open_issues?: number;
  approvals?: ApprovalRow[];
}

/** GET /api/snapshot：Live 模式下整本书的状态（形状对齐 ZhushuangDataset，正文按版本另取） */
export interface LiveSnapshot {
  book_title: string;
  n_chapters: number;
  machine: { state: string; ch: number; round: number; version: number | null; note?: string | null };
  preset: string;
  /** 当前生效的审批策略表 gate → manual | auto | always（classic / custom 也能说清每个审批点的行为） */
  gates?: Record<string, string>;
  /** 设定集 / 粗纲 / 接管这些全书级审批点的留痕 */
  book_approvals?: ApprovalRow[];
  gate_mode: "auto" | "gated";
  paused: boolean;
  /** 导入残稿 / 提纲后的接管信息（AWAIT_ONBOARD 审阅页用）；不是导入的工程为 null */
  onboard?: {
    mode: "manuscript" | "outline" | "manuscript+outline";
    written_ch: number;
    start_ch: number;
    n_chapters: number;
    prompt?: string;
    style_asset_id?: string | null;
    blend_style?: boolean;
    approved: boolean;
  } | null;
  telemetry: { spent_chars: number; llm_calls: number; sessions: number };
  bible: BiblePlan | null;
  outline: OutlinePlan | null;
  style: Record<string, unknown> | null;
  approved: { bible: boolean; outline: boolean; style: boolean };
  entities: Entity[];
  world_rules: WorldRule[];
  threads: ThreadRuntimeStatus[];
  thread_events: ThreadEvent[];
  deltas: Delta[];
  facts: Fact[];
  notes: NoteItem[];
  chapters: ChapterMeta[];
  chapter_versions: Record<string, VersionMeta[]>;
  seq: Record<string, number>;
  books: BookInfo[];
}

export interface ZhushuangDataset {
  book_title: string;
  n_chapters: number;
  telemetry: {
    spent_chars: number;
    llm_calls: number;
    sessions: number;
  };
  bible: BiblePlan;
  outline: OutlinePlan;
  entities: Entity[];
  world_rules: WorldRule[];
  threads: Thread[];
  thread_events: ThreadEvent[];
  deltas: Delta[];
  facts: Fact[];
  notes: NoteItem[];
  chapters: ChapterMeta[];
  chapter_versions: Record<string, VersionMeta[]>;
  versions: Record<string, VersionBundle>;
}

export type PipelineStage = "plan" | "draft" | "review" | "canon";
export type WorkspaceMode = "writer" | "director";
export type CenterDocView =
  | "chapter"
  | "onboard"
  | "knowledge"
  | "bible"
  | "outline"
  | "style"
  | "impact"
  | "series";
export type RightDrawerTab = "artifacts" | "context" | "copilot";

export type LauncherMode = "new" | "continue" | "outline";

export type StyleSourceKind =
  | "preset"
  | "author"
  | "local_rag"
  | "web"
  | "manuscript"
  | "hybrid"
  | "custom";

export interface StyleAssetItem {
  id: string;
  name: string;
  source_kind: StyleSourceKind;
  source_ref: string;
  tags: string[];
  chunk_count: number;
  rag_enabled: boolean;
  card: {
    metrics: {
      pov: string;
      quote_style: string;
      avg_para_chars: number;
      short_para_ratio: number;
      long_para_ratio?: number;
      dialogue_ratio: number;
      avg_sent_chars?: number;
    };
    narrative_voice: string;
    pacing_habit: string;
    structural_craft?: string;
    dialogue_archetypes?: string;
    banned_words: string[];
    exemplars: Array<{ kind: string; ch?: number; text: string }>;
  };
}

export interface StyleSandboxResult {
  scene_prompt: string;
  text: string;
  paragraphs: string[];
  craft_note: string;
  actual_metrics: Record<string, number | string>;
  target_metrics: Record<string, number | string>;
  used_exemplars: Array<{ kind: string; ch?: number; text: string; score?: number }>;
}

export interface OnboardInfo {
  mode: "manuscript" | "outline" | "manuscript+outline";
  writtenCh: number;
  startCh: number;
  nChapters: number;
  prompt: string;
  approved: boolean;
  lastUpdatedTargets: string[];
  styleAssetId?: string | null;
  blendStyle?: boolean;
}

export interface BookshelfItem {
  id: string;
  title: string;
  genreTag: string;
  state: string;
  writtenChs: number;
  nChapters: number;
  onboardMode?: OnboardInfo["mode"] | null;
}

export interface RouterProposedTask {
  id: number;
  kind: "change_setting" | "rewrite" | "adjust_outline" | "adjust_style";
  intent: string;
  slots: Record<string, unknown>;
  preview: string;
  status: "proposed" | "confirmed" | "cancelled" | "done";
  createdAt: string;
}

export interface ImpactAffectedChapter {
  ch: number;
  title: string;
  version: number;
  pid: string;
  quote: string;
  message: string;
  proposedPatch: string;
  decision: "auto" | "manual" | "keep";
  repaired?: boolean;
}

export interface CopilotMessage {
  id: string;
  role: "author" | "router";
  text: string;
  timestamp: string;
  telemetry?: {
    intent: string;
    slots: Record<string, unknown>;
    latencyMs: number;
    charsIn: number;
    charsOut: number;
  };
  factsCard?: Fact[];
  taskProposal?: RouterProposedTask;
  impactReport?: {
    fromCh: number;
    summary: string;
    chapters: ImpactAffectedChapter[];
    swept?: boolean;
  };
}

export type DemoPresetId =
  | "ch6-review"
  | "ch6-plan"
  | "ch6-canon"
  | "ch30-finale"
  | "impact-sweep"
  | "bible-outline";
