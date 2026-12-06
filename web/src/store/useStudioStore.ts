"use client";

import { create } from "zustand";
import rawZhushuang from "@/data/zhushuang.json";
import { buildYeyuPreset } from "@/data/secondBookPreset";
import {
  BiblePlan,
  BookshelfItem,
  CenterDocView,
  ChapterMeta,
  ChapterPlan,
  CopilotMessage,
  Delta,
  DemoPresetId,
  Entity,
  ExtractionResult,
  Fact,
  ImpactAffectedChapter,
  LauncherMode,
  NoteItem,
  OnboardInfo,
  OutlinePlan,
  Paragraph,
  PipelineStage,
  ReviewIssue,
  RightDrawerTab,
  RulingKind,
  SceneItem,
  StyleAssetItem,
  StyleSandboxResult,
  StyleSourceKind,
  Thread,
  ThreadEvent,
  VersionBundle,
  WorldRule,
  WorkspaceMode,
  ZhushuangDataset,
  LiveSnapshot,
  NewBookForm,
} from "@/types/studio";
import { entityLabel, getStateAfter, replayFactsFromDeltas, type SeqMap } from "@/lib/canonEngine";
import {
  activeChapterOf,
  machineChapter,
  buildDefaultCanonChecks,
  canvasFromBundle,
  afterCanonHint,
  GATE_LABEL,
  impactChapters,
  liveBookSnapshot,
  liveGate,
  paragraphPatches,
  stageFromMachine,
  styleFromBackend,
  versionFor,
  viewFromMachine,
  type ImpactRow,
  type LiveGate,
} from "@/lib/liveMapper";
import { resolveHunkInParagraphs } from "@/lib/diff";
import {
  analyzeStyleMetrics,
  parseManuscriptText,
  parseMultipleChapterFiles,
  pickStyleExemplars,
} from "@/lib/manuscriptParser";
import { DEFAULT_STYLE_ASSETS, assetToStyleProfile } from "@/data/stylePresets";
import { ApiError, studioApi, type CanonRejectReason } from "@/lib/apiClient";

const DATASET = rawZhushuang as unknown as ZhushuangDataset;

function deepClone<T>(val: T): T {
  return JSON.parse(JSON.stringify(val));
}

export interface StyleProfile {
  assetId?: string | null;
  assetName?: string;
  sourceKind?: StyleSourceKind;
  ragEnabled?: boolean;
  pov: string;
  quoteStyle: string;
  avgParaChars: number;
  shortParaRatio: number;
  dialogueRatio: number;
  narrativeVoice: string;
  pacingHabit: string;
  structuralCraft?: string;
  dialogueArchetypes?: string;
  bannedWords: string[];
  characterVoices: Array<{ entity: string; name: string; voice: string }>;
  exemplars: Array<{ ch: number; kind: string; text: string }>;
}

export interface BookSnapshot {
  id: string;
  bookTitle: string;
  genreTag: string;
  nChapters: number;
  activeCh: number;
  activeVersionLabel: string;
  machineState: string;
  machineNote: string | null;
  pipelineStage: PipelineStage;
  manuscriptMode: "prose" | "diff";
  centerView: CenterDocView;
  spentChars: number;
  llmCalls: number;
  sessionsCount: number;
  onboardInfo: OnboardInfo | null;
  bible: BiblePlan;
  bibleApproved: boolean;
  outline: OutlinePlan;
  outlineApproved: boolean;
  styleProfile: StyleProfile;
  entities: Entity[];
  worldRules: WorldRule[];
  threads: Thread[];
  threadEvents: ThreadEvent[];
  deltas: Delta[];
  facts: Fact[];
  notes: NoteItem[];
  chapters: ChapterMeta[];
  versionsMap: Record<string, VersionBundle>;
  baseParagraphs: Paragraph[];
  workingParagraphs: Paragraph[];
  activeScenes: SceneItem[];
  activeIssues: ReviewIssue[];
  issueChoices: Record<number, "approve" | "alt" | "ignore">;
  beatAnnotations: Record<string, string>;
  activeExtraction: ExtractionResult | null;
  canonCheckedKeys: Record<string, boolean>;
  canonCommittedChs: number[];
  activeContextPack: Array<{ name: string; chars: number; truncated: boolean }>;
  pinnedEntityIds: string[];
  knowledgeSliderCh: number;
}

const ZHUSHUANG_STYLE: StyleProfile = {
  pov: "第三人称有限视角（主跟沈砚，关键场切严敬堂/洛七）",
  quoteStyle: "“……”",
  avgParaChars: 148,
  shortParaRatio: 0.34,
  dialogueRatio: 0.28,
  narrativeVoice:
    "冷峻克制、器物与触感先行：以霜、铁锈、泥封、炭火、骨缝冷意等具象物象承载情绪，不直接抒情喊口号。",
  pacingHabit:
    "长段铺陈环境压迫与动作细节，关键反转处突用一两句极短段收束（如「骸认血不认修。」「今日不出集的盘算，到此为止。」）。",
  bannedWords: ["不禁心中暗想", "嘴角勾起一抹邪魅", "恐怖如斯", "刹那间电光火石", "倒吸一口凉气"],
  characterVoices: [
    {
      entity: "c_shenyan",
      name: "沈砚",
      voice: "话少、问句短促，试探旁人时先盯手势与器物破绽，不轻易亮底牌。",
    },
    {
      entity: "c_laozhou",
      name: "老周",
      voice: "市井骂咧与醉话打掩护，真到点醒时只丢半句硬邦邦的忌讳，说完便赶人。",
    },
    {
      entity: "c_yanjingtang",
      name: "严敬堂",
      voice: "官样章程腔，字字不提私怨只谈「名分、册子、规矩」，越温和越见杀机。",
    },
    {
      entity: "c_luoqi",
      name: "洛七",
      voice: "冷淡算账口吻，谈药与价码毫不含糊，提及白鸦楼时极度惜字。",
    },
  ],
  exemplars: [
    {
      ch: 1,
      kind: "寒夜器物描写",
      text: "雨夹着碎雪往泥里砸，霜叶坡下没一处干土。沈砚把下巴抵在泥水里，指节抠进石缝，摸到一枚两指宽、背面铸着三只鸦爪的薄铜牌。",
    },
    {
      ch: 6,
      kind: "伏笔对白节奏",
      text: "“他真坐化了？那老道百年都熬下来了，怎么说绝气就绝气——”老周话到一半自己噎住，随即把讣告抄白揭下来揉成一团，反手塞进灶膛。",
    },
    {
      ch: 30,
      kind: "高潮短句收束",
      text: "骸认血不认修。剑气自下反冲，一股极冷的劲顺着他的掌纹往上走，走一寸冻一寸；他胸口那粒金丹在皮下裂开，一声极轻的响，像冰面被人用指甲弹了一下。",
    },
  ],
};

function synthesizePlanForChapter(
  ch: number,
  outlineSummary: string,
  entities: Entity[],
  threads: Thread[],
  prevDay: number
): ChapterPlan {
  const chars = entities.filter((e) => e.kind === "character" && e.status === "active");
  const locs = entities.filter((e) => e.kind === "location" && e.status === "active");
  const mainChars = chars.slice(0, 2).map((c) => c.id);
  const loc1 = locs[0]?.id || "l_scene_1";
  const loc2 = locs[1]?.id || loc1;

  const clauses = (outlineSummary || `推进第 ${ch} 章核心冲突与人物关系演化`)
    .split(/[；。！]/)
    .map((s) => s.trim())
    .filter(Boolean);

  const dueThread = threads.find((t) => t.plant_ch === ch || t.payoff_ch === ch) || threads[0];

  const beats =
    clauses.length >= 2
      ? clauses.slice(0, 4).map((cl, idx) => ({
          id: `b${idx + 1}`,
          scene: idx === 0 ? "s1" : "s2",
          text: cl,
          threads:
            idx === clauses.length - 1 && dueThread
              ? [
                  {
                    thread: dueThread.id,
                    kind: (dueThread.payoff_ch === ch ? "resolve" : "advance") as
                      | "plant"
                      | "advance"
                      | "resolve",
                  },
                ]
              : [],
        }))
      : [
          {
            id: "b1",
            scene: "s1",
            text: `承接上一章末尾悬念，围绕「${outlineSummary || "本章核心目标"}」展开开场试探与环境铺垫。`,
            threads: [],
          },
          {
            id: "b2",
            scene: "s1",
            text: "核心对峙与行动推进：在场角色围绕关键器物或线索正面交锋，暴露新的信息缺口。",
            threads: dueThread ? [{ thread: dueThread.id, kind: "advance" as const }] : [],
          },
          {
            id: "b3",
            scene: "s2",
            text: "章末收束与钩子：局势发生转折，主角做出下一步决断并留下新的悬念。",
            threads: [],
          },
        ];

  return {
    story_day: prevDay + 1,
    scenes: [
      { id: "s1", location: loc1, characters: mainChars },
      { id: "s2", location: loc2, characters: mainChars.slice(0, 2) },
    ],
    beats,
  };
}

function synthesizeDraftFromPlan(
  ch: number,
  chTitle: string,
  plan: ChapterPlan,
  entities: Entity[],
  style: StyleProfile
): Paragraph[] {
  const isFirstPov = style.pov.includes("第一人称");
  const mainChar = entities.find((e) => e.kind === "character");
  const protagonist = isFirstPov ? "我" : mainChar?.name || "主角";

  const out: Paragraph[] = [];
  plan.beats.forEach((beat, idx) => {
    const scObj = plan.scenes.find((s) => s.id === beat.scene) || plan.scenes[0];
    const locName = scObj ? entityLabel(entities, scObj.location) : "旧巷";
    const others = (scObj?.characters || [])
      .map((cid) => entityLabel(entities, cid))
      .filter((n) => n !== mainChar?.name);
    const otherName = others[0] || "对方";

    const pid1 = `p${String(ch).padStart(3, "0")}-${String(out.length + 1).padStart(3, "0")}`;
    out.push({
      seq: out.length,
      pid: pid1,
      scene: beat.scene,
      text:
        idx === 0
          ? `夜色压在${locName}的檐角上，风里带着一股散不去的潮寒气。${protagonist}按住袖底旧物，目光扫过暗处的动静——${beat.text.replace(/^[，。；\s]+/, "")}`
          : `${locName}内的灯火晃了一晃。顺着方才露出的端倪，局势再无转圜余地：${beat.text.replace(/^[，。；\s]+/, "")}`,
    });

    const pid2 = `p${String(ch).padStart(3, "0")}-${String(out.length + 1).padStart(3, "0")}`;
    out.push({
      seq: out.length,
      pid: pid2,
      scene: beat.scene,
      text:
        idx === plan.beats.length - 1
          ? `“此事到此还未完。”${otherName}把声音压得极低，指节在案沿轻轻一叩。${protagonist}没有多言，只将这一条线索暗暗记在心底，转身没入${locName}外更深的夜色之中。`
          : `${otherName}停下脚步，目光在${protagonist}袖口顿了一瞬，话只说了一半便咽了回去。空气里只剩下器物相抵的细碎轻响，每一息都在印证《${chTitle}》背后的暗流。`,
    });
  });
  return out;
}

function buildLiveExtractionFromParagraphs(
  ch: number,
  chTitle: string,
  paras: Paragraph[],
  entities: Entity[],
  threads: Thread[],
  storyDay: number
): ExtractionResult {
  const mainChar = entities.find((e) => e.kind === "character") || entities[0];
  const locEnt = entities.find((e) => e.kind === "location");
  const pFirst = paras[0]?.text || "";
  const pLast = paras[paras.length - 1]?.text || pFirst;
  const quote1 = pLast.slice(0, Math.min(28, pLast.length)) || "完成本章关键行动推进";
  const quote2 = pFirst.slice(0, Math.min(26, pFirst.length)) || "夜色压在檐角上";

  const deltas: ExtractionResult["deltas"] = [];
  if (mainChar) {
    deltas.push({
      entity: mainChar.id,
      slot: "目标",
      key: "",
      op: "set",
      value: `完成《${chTitle}》布局后，继续向下一阶段线索推进`,
      days: 3,
      quote: quote1,
      pid: paras[paras.length - 1]?.pid || `p${String(ch).padStart(3, "0")}-001`,
    });
    if (locEnt) {
      deltas.push({
        entity: mainChar.id,
        slot: "位置",
        key: "",
        op: "set",
        value: locEnt.id,
        days: 1,
        quote: quote2,
        pid: paras[0]?.pid || `p${String(ch).padStart(3, "0")}-001`,
      });
    }
  }

  const activeThread = threads[0];
  return {
    deltas,
    threads: activeThread
      ? [{ thread: activeThread.id, kind: "advance", quote: quote1 }]
      : [],
    new_entities: [],
    new_aliases: [],
    notes: mainChar
      ? [
          {
            entity: mainChar.id,
            text: `第 ${ch} 章《${chTitle}》关键细节归档，供后文词面召回。`,
            quote: quote2,
            pid: paras[0]?.pid,
          },
        ]
      : [],
    rejected: [],
    story_day: storyDay,
    summary: `第 ${ch} 章《${chTitle}》定稿摘要：${pFirst.slice(0, 48)}……`,
  };
}

function buildCh6CuratedState() {
  // Strip pre-existing current pointer on chapters > 5 so Ch 7..30 genuinely behave as upcoming chapters ready to plan & write!
  const chapters = deepClone(DATASET.chapters).map((c) => ({
    ...c,
    current: c.ch <= 6 ? c.current : null,
    final: c.ch <= 5,
    plan_approved: c.ch <= 5,
  }));

  const v13 = deepClone(DATASET.versions["13"]);
  const v14 = deepClone(DATASET.versions["14"]);
  const v16 = deepClone(DATASET.versions["16"]);

  const issue45 = deepClone(v14.issues.find((i) => i.id === 45));
  const combinedIssues: ReviewIssue[] = v13.issues.map((iss) => {
    if (iss.id === 43 || iss.id === 44) {
      return { ...iss, status: "open", ruling: null };
    }
    return iss;
  });
  if (issue45) {
    combinedIssues.splice(2, 0, { ...issue45, status: "open", ruling: null });
  }

  const sevRank: Record<string, number> = { high: 0, medium: 1, low: 2 };
  combinedIssues.sort((a, b) => {
    const aBlk = a.status === "open" && a.action !== "drop" && a.action !== "none" ? 0 : 1;
    const bBlk = b.status === "open" && b.action !== "drop" && b.action !== "none" ? 0 : 1;
    if (aBlk !== bBlk) return aBlk - bBlk;
    return (sevRank[a.severity] ?? 9) - (sevRank[b.severity] ?? 9) || a.id - b.id;
  });

  const curatedExtraction: ExtractionResult = deepClone(
    v16.extraction || {
      deltas: [],
      notes: [],
      threads: [],
      new_entities: [],
      new_aliases: [],
      rejected: [],
      story_day: 6,
      summary: "",
    }
  );
  if (curatedExtraction.new_entities.length === 0) {
    curatedExtraction.new_entities.push({
      id: "i_daishuzhuyin",
      kind: "item",
      name: "代署朱印",
      quote: "讣告底下落款只有“执法堂代署”与一枚朱印",
    });
  }

  const deltasUpTo5 = deepClone(DATASET.deltas).filter((d) => d.ch <= 5);
  const entities = deepClone(DATASET.entities).map((e) =>
    e.id === "i_daishuzhuyin" ? { ...e, status: "proposed" as const, first_ch: 6 } : e
  );
  const factsUpTo5 = replayFactsFromDeltas(entities, deltasUpTo5);
  const threadEventsUpTo5 = deepClone(DATASET.thread_events).filter((e) => e.ch <= 5);
  const notesUpTo5 = deepClone(DATASET.notes).filter((n) => n.ch <= 5);

  return {
    chapters,
    entities,
    deltas: deltasUpTo5,
    facts: factsUpTo5,
    threadEvents: threadEventsUpTo5,
    notes: notesUpTo5,
    baseParagraphs: v13.paragraphs,
    workingParagraphs: v14.paragraphs,
    activeScenes: v14.scenes,
    activeIssues: combinedIssues,
    activeExtraction: curatedExtraction,
    activeContextPack: v14.context_pack.length ? v14.context_pack : chapters[5]?.context_pack || [],
  };
}

function buildInitialSnapshots(): Record<string, BookSnapshot> {
  const z = buildCh6CuratedState();
  const zChoices: Record<number, "approve" | "alt" | "ignore"> = {};
  for (const iss of z.activeIssues) {
    if (iss.status === "open" && iss.action !== "drop" && iss.action !== "none") {
      zChoices[iss.id] = "approve";
    }
  }

  const zhushuangSnap: BookSnapshot = {
    id: "zhushuang",
    bookTitle: DATASET.book_title,
    genreTag: "武侠修仙 · 连载中",
    nChapters: DATASET.n_chapters,
    activeCh: 6,
    activeVersionLabel: "v14 (对比初稿 v13)",
    machineState: "AWAIT_HUMAN",
    machineNote: "第 6 章审校：检出牧千秋闭死关硬伤、药膏天数冲突及老周旧身份拍板",
    pipelineStage: "review",
    manuscriptMode: "diff",
    centerView: "chapter",
    spentChars: 3_842_610,
    llmCalls: 268,
    sessionsCount: 49,
    onboardInfo: null,
    bible: deepClone(DATASET.bible),
    bibleApproved: true,
    outline: deepClone(DATASET.outline),
    outlineApproved: true,
    styleProfile: deepClone(ZHUSHUANG_STYLE),
    entities: z.entities,
    worldRules: deepClone(DATASET.world_rules),
    threads: deepClone(DATASET.threads),
    threadEvents: z.threadEvents,
    deltas: z.deltas,
    facts: z.facts,
    notes: z.notes,
    chapters: z.chapters,
    versionsMap: deepClone(DATASET.versions),
    baseParagraphs: z.baseParagraphs,
    workingParagraphs: z.workingParagraphs,
    activeScenes: z.activeScenes,
    activeIssues: z.activeIssues,
    issueChoices: zChoices,
    beatAnnotations: {
      b2: "注意强调讣告落款缺宗主白玉信印，与先封山后发丧形成互证",
    },
    activeExtraction: z.activeExtraction,
    canonCheckedKeys: buildDefaultCanonChecks(z.activeExtraction),
    canonCommittedChs: [1, 2, 3, 4, 5],
    activeContextPack: z.activeContextPack,
    pinnedEntityIds: ["c_shenyan", "c_laozhou", "c_yanjingtang", "c_luoqi", "c_muqiangu"],
    knowledgeSliderCh: 5,
  };

  const y = buildYeyuPreset();
  const yeyuSnap: BookSnapshot = {
    id: y.id,
    bookTitle: y.bookTitle,
    genreTag: y.genreTag,
    nChapters: y.nChapters,
    activeCh: 4,
    activeVersionLabel: "待接管确认",
    machineState: "AWAIT_ONBOARD",
    machineNote: "已导入前 3 章原稿并完成设定反推、第一人称文风蒸馏与第 4–12 章续写粗纲，请审阅接管报告",
    pipelineStage: "plan",
    manuscriptMode: "prose",
    centerView: "onboard",
    spentChars: 428_900,
    llmCalls: 19,
    sessionsCount: 6,
    onboardInfo: y.onboardInfo,
    bible: y.bible,
    bibleApproved: true,
    outline: y.outline,
    outlineApproved: false,
    styleProfile: y.styleProfile,
    entities: y.entities,
    worldRules: y.worldRules,
    threads: y.threads,
    threadEvents: y.threadEvents,
    deltas: y.deltas,
    facts: y.facts,
    notes: y.notes,
    chapters: y.chapters,
    versionsMap: y.versionsMap,
    baseParagraphs: [],
    workingParagraphs: [],
    activeScenes: y.chapters[3]?.plan?.scenes || [],
    activeIssues: [],
    issueChoices: {},
    beatAnnotations: {},
    activeExtraction: null,
    canonCheckedKeys: {},
    canonCommittedChs: [1, 2, 3],
    activeContextPack: y.chapters[3]?.context_pack || [],
    pinnedEntityIds: ["c_guchangdeng", "c_suzhi", "c_peishu", "i_baizhideng"],
    knowledgeSliderCh: 3,
  };

  return {
    zhushuang: zhushuangSnap,
    [y.id]: yeyuSnap,
  };
}

function summarizeBookshelf(snaps: Record<string, BookSnapshot>): BookshelfItem[] {
  return Object.values(snaps).map((b) => ({
    id: b.id,
    title: b.bookTitle,
    genreTag: b.genreTag,
    state: b.machineState,
    writtenChs: b.canonCommittedChs.length,
    nChapters: b.nChapters,
    onboardMode: b.onboardInfo?.mode || null,
  }));
}

const INITIAL_COPILOT_MESSAGES: CopilotMessage[] = [
  {
    id: "m-welcome",
    role: "router",
    text: "Super-Agent Router 已就绪。支持 5 类受控指令：查设定（SQL 零幻觉取证）、改设定（预览确认 + 跨章单向扫描修复）、重写章节、调整后续粗纲、暂停/恢复流水线。",
    timestamp: "14:30",
    telemetry: {
      intent: "system_ready",
      slots: { router_intents: 5 },
      latencyMs: 12,
      charsIn: 0,
      charsOut: 0,
    },
  },
];

export interface StudioState {
  // Multi-Book Shelf & Modals
  activeBookId: string;
  genreTag: string;
  bookshelf: BookshelfItem[];
  bookSnapshots: Record<string, BookSnapshot>;
  launcherOpen: boolean;
  launcherInitialMode: LauncherMode;
  exportModalOpen: boolean;
  onboardInfo: OnboardInfo | null;

  // Mode & Layout
  dataSourceMode: "mock" | "live";
  liveApiUrl: string;
  liveConnected: boolean;
  /** Live：最近一次 /api/snapshot（状态机游标、各章版本都从这里查） */
  liveSnapshot: LiveSnapshot | null;
  /** 章号 → 故事顺序。Live 下来自后端；离线演示为空，面板退回按章号比较 */
  chapterSeq: SeqMap;
  /** 连上 Live 之前正在看的演示书：切回离线时恢复它 */
  mockBookIdBeforeLive: string | null;
  /** Live：后端后台推进器（跑模型的步骤在后台执行，界面据此显示「后端处理中」） */
  liveRunner: LiveRunner;
  /** Live：SSE 是否连着（断了 EventSource 会自己重连） */
  liveStreamOk: boolean;
  /** Live：正在等一个同步的后端请求（改设定集、重拟问题方案这类要等模型的），顶栏显示 */
  liveBusy: string | null;
  /** Live：本地改过细纲、还没提交的那一章（批准或退回时一起发给后端；刷新时保留） */
  livePlanDirty: number | null;
  workspaceMode: WorkspaceMode;
  zenMode: boolean;
  gateMode: "auto" | "gated";
  canonRejectReasons: Record<string, CanonRejectReason>;
  centerView: CenterDocView;
  rightTab: RightDrawerTab;
  activePreset: DemoPresetId;
  toastMessage: string | null;

  // Machine & Pipeline State
  bookTitle: string;
  nChapters: number;
  activeCh: number;
  activeVersionLabel: string;
  machineState: string;
  machineNote: string | null;
  pipelineStage: PipelineStage;
  manuscriptMode: "prose" | "diff";
  spentChars: number;
  llmCalls: number;
  sessionsCount: number;

  // Global Style Asset Library & RAG status
  styleAssets: StyleAssetItem[];
  embedConfigured: boolean;

  // Book & Canon Data
  bible: BiblePlan;
  bibleApproved: boolean;
  outline: OutlinePlan;
  outlineApproved: boolean;
  styleProfile: StyleProfile;
  entities: Entity[];
  worldRules: WorldRule[];
  threads: Thread[];
  threadEvents: ThreadEvent[];
  deltas: Delta[];
  facts: Fact[];
  notes: NoteItem[];
  chapters: ChapterMeta[];
  versionsMap: Record<string, VersionBundle>;

  // Current Chapter Working Canvas
  baseParagraphs: Paragraph[];
  workingParagraphs: Paragraph[];
  activeScenes: SceneItem[];
  activeIssues: ReviewIssue[];
  issueChoices: Record<number, "approve" | "alt" | "ignore">;
  beatAnnotations: Record<string, string>;
  activeExtraction: ExtractionResult | null;
  canonCheckedKeys: Record<string, boolean>;
  canonCommittedChs: number[];
  activeContextPack: Array<{ name: string; chars: number; truncated: boolean }>;

  // Bidirectional Highlight & Context @
  highlightedPid: string | null;
  focusedIssueId: number | null;
  pinnedEntityIds: string[];
  knowledgeSliderCh: number;
  knowledgeSelectedKind: "all" | Entity["kind"] | "threads" | "rules";
  selectedEntityId: string | null;

  // Router Copilot
  copilotMessages: CopilotMessage[];

  // Multi-book & Launcher / Export / Onboard Actions
  switchBook: (bookId: string) => void;
  openLauncher: (mode?: LauncherMode) => void;
  closeLauncher: () => void;
  setExportModalOpen: (open: boolean) => void;
  createNewNovelFromIdea: (params: {
    title: string;
    idea: string;
    nChapters: number;
    styleAssetId?: string | null;
  }) => Promise<void>;
  importContinuationNovel: (params: {
    mode: "manuscript" | "outline" | "manuscript+outline";
    title: string;
    files: Array<{ name: string; content: string }>;
    manuscriptText: string;
    manuscriptPath: string;
    outlineText: string;
    outlinePath: string;
    prompt: string;
    totalChapters: number;
    styleAssetId?: string | null;
    blendStyle?: boolean;
  }) => Promise<void>;
  reviseOnboardPlan: (feedback: string) => void;
  approveOnboardAndStart: () => void;

  // Style Asset Library & Workshop Actions
  refreshStyleAssets: () => Promise<void>;
  mountStyleToCurrentBook: (assetId: string, blend?: boolean) => Promise<void>;
  exportCurrentBookStyleToLibrary: (name?: string) => Promise<StyleAssetItem | null>;
  deleteStyleAssetFromLibrary: (assetId: string) => Promise<void>;
  distillAuthorToLibrary: (params: {
    author: string;
    work?: string;
    extraHint?: string;
    cardName?: string;
  }) => Promise<StyleAssetItem>;
  distillLocalToLibrary: (params: {
    files?: Array<{ name: string; content: string; encoding?: "utf-8" | "base64" }>;
    sourcePath?: string;
    rawText?: string;
    title?: string;
    extraHint?: string;
    maxChunks?: number;
  }) => Promise<StyleAssetItem>;
  distillWebToLibrary: (params: {
    query?: string;
    urls?: string;
    extraHint?: string;
    cardName?: string;
  }) => Promise<StyleAssetItem>;
  previewStyleInSandbox: (params: {
    scenePrompt: string;
    assetId?: string;
    useCurrentBook?: boolean;
  }) => Promise<StyleSandboxResult>;

  // Core Actions
  loadPreset: (preset: DemoPresetId) => void;
  showToast: (msg: string) => void;
  setWorkspaceMode: (mode: WorkspaceMode) => void;
  toggleZenMode: () => void;
  setGateMode: (mode: "auto" | "gated") => void;
  /** Live：暂停 / 继续后台推进（当前这一步做完后停；继续时后端重新拉起推进器） */
  setLivePaused: (paused: boolean) => void;
  setCenterView: (view: CenterDocView) => void;
  setRightTab: (tab: RightDrawerTab) => void;
  setManuscriptMode: (mode: "prose" | "diff") => void;
  setPipelineStage: (stage: PipelineStage) => void;
  selectChapter: (ch: number) => void;
  startNextChapter: () => void;

  // Bidirectional jump
  jumpToParagraphAndIssue: (pid: string | null, issueId: number | null) => void;

  // Editor, AI Drafting & @ Mentions
  generateChapterPlanForActiveCh: () => void;
  updateBeatText: (beatId: string, text: string) => void;
  addBeatToPlan: (sceneId: string, text: string) => void;
  deleteBeatFromPlan: (beatId: string) => void;
  generateDraftByAI: () => void;
  startManualDraft: () => void;
  addNewParagraph: () => string;
  aiPolishParagraph: (pid: string, styleMode: "expand" | "tighten") => void;
  updateParagraphText: (pid: string, text: string) => void;
  splitParagraphAfter: (pid: string, beforeText: string, afterText: string) => string;
  pinEntity: (entityId: string) => void;
  unpinEntity: (entityId: string) => void;

  // Inline Diff Actions
  resolveDiffHunk: (hunkId: string, decision: "accept" | "reject") => void;
  resolveAllDiffHunks: (decision: "accept" | "reject") => void;

  // BeatSheet Actions
  setBeatAnnotation: (beatId: string, note: string) => void;
  reviseBeatSheet: (feedback: string) => void;
  approveBeatSheetAndDraft: () => void;
  runCheckFromDraft: () => void;

  // ReviewIssue Actions
  setIssueChoice: (issueId: number, choice: "approve" | "alt" | "ignore") => void;
  applyIssueRuling: (issueId: number, ruling: RulingKind, note?: string) => void;
  reproposeIssuePlan: (issueId: number, feedback: string) => void;
  submitReviewAndAdvance: () => void;

  // CanonDiff Actions
  toggleCanonCheck: (key: string) => void;
  setCanonRejectReason: (key: string, reason: CanonRejectReason) => void;
  setAllCanonChecks: (checked: boolean) => void;
  commitCanonWriteback: () => void;
  /** Live：事后补审一章自动放行的结果（D34） */
  postReviewChapter: (ch: number) => void;
  /** Live：多部连载（D37、D41、D42） */
  startNewBook: (form: NewBookForm) => void;
  resolveBookThread: (tid: string, how: "close" | "promote") => void;
  addBookCast: (bookId: string, entityIds: string[]) => void;

  // Global Bible / Outline / Style Actions
  reviseGlobalPlan: (kind: "bible" | "outline" | "style", feedback: string) => void;
  approveGlobalPlan: (kind: "bible" | "outline") => void;

  // Knowledge Explorer Actions
  setKnowledgeSliderCh: (ch: number) => void;
  setKnowledgeSelectedKind: (kind: "all" | Entity["kind"] | "threads" | "rules") => void;
  setSelectedEntityId: (id: string | null) => void;

  // Copilot Router Actions
  sendCopilotCommand: (text: string) => Promise<void>;
  confirmRouterTask: (msgId: string, taskId: number) => void;
  cancelRouterTask: (msgId: string, taskId: number) => void;
  setImpactChapterDecision: (msgId: string, ch: number, decision: "auto" | "manual" | "keep") => void;
  executeImpactSweep: (msgId: string) => void;

  // Dual-Mode Live API Toggle
  toggleDataSourceMode: () => Promise<void>;
  /** Live：从后端整体加载当前工程。keepCh = 刷新时留在当前章（否则跳到状态机正在处理的章） */
  hydrateLive: (opts?: { keepCh?: boolean }) => Promise<void>;
  /** Live：打开第 ch 章（拉这一章该显示的版本） */
  loadLiveChapter: (ch: number) => Promise<void>;
  /** Live：防抖 + 单飞地刷新一次（SSE 事件、动作完成后都调它）；follow = 跟着状态机跳到它正在处理的章 */
  refreshLive: (opts?: { follow?: boolean }) => void;
  /** Live：把本章本地改过的段落一次提交（一个新版本） */
  saveLiveEdits: () => Promise<void>;
  /** Live：放弃本章本地改动，回到已保存的版本 */
  discardLiveEdits: () => void;
}

function captureCurrentSnapshot(s: StudioState): BookSnapshot {
  return {
    id: s.activeBookId,
    bookTitle: s.bookTitle,
    genreTag: s.genreTag,
    nChapters: s.nChapters,
    activeCh: s.activeCh,
    activeVersionLabel: s.activeVersionLabel,
    machineState: s.machineState,
    machineNote: s.machineNote,
    pipelineStage: s.pipelineStage,
    manuscriptMode: s.manuscriptMode,
    centerView: s.centerView,
    spentChars: s.spentChars,
    llmCalls: s.llmCalls,
    sessionsCount: s.sessionsCount,
    onboardInfo: s.onboardInfo,
    bible: s.bible,
    bibleApproved: s.bibleApproved,
    outline: s.outline,
    outlineApproved: s.outlineApproved,
    styleProfile: s.styleProfile,
    entities: s.entities,
    worldRules: s.worldRules,
    threads: s.threads,
    threadEvents: s.threadEvents,
    deltas: s.deltas,
    facts: s.facts,
    notes: s.notes,
    chapters: s.chapters,
    versionsMap: s.versionsMap,
    baseParagraphs: s.baseParagraphs,
    workingParagraphs: s.workingParagraphs,
    activeScenes: s.activeScenes,
    activeIssues: s.activeIssues,
    issueChoices: s.issueChoices,
    beatAnnotations: s.beatAnnotations,
    activeExtraction: s.activeExtraction,
    canonCheckedKeys: s.canonCheckedKeys,
    canonCommittedChs: s.canonCommittedChs,
    activeContextPack: s.activeContextPack,
    pinnedEntityIds: s.pinnedEntityIds,
    knowledgeSliderCh: s.knowledgeSliderCh,
  };
}

export interface LiveRunner {
  running: boolean;
  stage: string;
  error: string | null;
}

let liveEvents: EventSource | null = null;
let refreshTimer: ReturnType<typeof setTimeout> | null = null;
let refreshInFlight = false;
let refreshPending = false;

/** 一份 BookSnapshot 铺到 state 上的字段。演示书切换、Live 连接 / 刷新 / 切工程都走这里，只有一份映射 */
function snapshotFields(target: BookSnapshot) {
  return {
    activeBookId: target.id,
    bookTitle: target.bookTitle,
    genreTag: target.genreTag,
    nChapters: target.nChapters,
    activeCh: target.activeCh,
    activeVersionLabel: target.activeVersionLabel,
    machineState: target.machineState,
    machineNote: target.machineNote,
    pipelineStage: target.pipelineStage,
    manuscriptMode: target.manuscriptMode,
    centerView: target.centerView,
    workspaceMode: (target.centerView === "bible" || target.centerView === "outline" ? "director" : "writer") as WorkspaceMode,
    spentChars: target.spentChars,
    llmCalls: target.llmCalls,
    sessionsCount: target.sessionsCount,
    onboardInfo: target.onboardInfo,
    bible: target.bible,
    bibleApproved: target.bibleApproved,
    outline: target.outline,
    outlineApproved: target.outlineApproved,
    styleProfile: target.styleProfile,
    entities: target.entities,
    worldRules: target.worldRules,
    threads: target.threads,
    threadEvents: target.threadEvents,
    deltas: target.deltas,
    facts: target.facts,
    notes: target.notes,
    chapters: target.chapters,
    versionsMap: target.versionsMap,
    baseParagraphs: target.baseParagraphs,
    workingParagraphs: target.workingParagraphs,
    activeScenes: target.activeScenes,
    activeIssues: target.activeIssues,
    issueChoices: target.issueChoices,
    beatAnnotations: target.beatAnnotations,
    activeExtraction: target.activeExtraction,
    canonCheckedKeys: target.canonCheckedKeys,
    canonCommittedChs: target.canonCommittedChs,
    activeContextPack: target.activeContextPack,
    pinnedEntityIds: target.pinnedEntityIds,
    knowledgeSliderCh: target.knowledgeSliderCh,
  };
}

type StoreSet = (partial: Partial<StudioState>) => void;
type StoreGet = () => StudioState;

function errText(e: unknown) {
  return e instanceof Error ? e.message : "后端未响应";
}

/** Live：当前章已保存版本的正文（本地改动都是和它比） */
function savedParagraphs(s: StudioState): Paragraph[] | null {
  if (!s.liveSnapshot) return null;
  const vid = versionFor(s.liveSnapshot, s.activeCh);
  return vid ? s.versionsMap[String(vid)]?.paragraphs ?? null : null;
}

/** Live：本章本地改了、还没保存的段落数（界面上的「保存修改」条用它） */
export function liveEditCount(s: StudioState): number {
  if (s.dataSourceMode !== "live") return 0;
  const saved = savedParagraphs(s);
  return saved ? Object.keys(paragraphPatches(saved, s.workingParagraphs)).length : 0;
}

export function currentLiveGate(s: StudioState): LiveGate {
  return liveGate(s.liveSnapshot, s.activeCh, s.liveRunner.running);
}

/** Live：回灌核准后推进器会跑到哪（离线演示返回 null，按钮保持原文案） */
export function canonCommitHint(s: StudioState): string | null {
  if (s.dataSourceMode !== "live" || !s.liveSnapshot) return null;
  return afterCanonHint(s.liveSnapshot.gates, s.activeCh, s.liveSnapshot.n_chapters);
}

/** 离开当前章 / 当前工程前，有没保存的正文改动就先问一句 */
function confirmDropEdits(s: StudioState): boolean {
  const n = liveEditCount(s);
  if (!n || typeof window === "undefined") return true;
  return window.confirm(`第 ${s.activeCh} 章还有 ${n} 段修改没保存，离开会丢掉这些修改。继续吗？`);
}

/**
 * Live 动作的统一写法：等后端返回 → 提示 → 刷新（以后端为准，不在本地模拟结果）。
 * 失败时把后端的报错原样提示给作者，同样刷新一次，让界面回到后端的真实状态。
 * follow 默认：作者正在看状态机处理的那一章就跟着状态机走，否则留在原地（和 SSE 刷新的规则一致）。
 */
async function liveCall<T>(
  set: StoreSet,
  get: StoreGet,
  what: string,
  fn: () => Promise<T>,
  opts: { ok?: string | ((r: T) => string); follow?: boolean } = {}
): Promise<T | null> {
  const s0 = get();
  const follow = opts.follow ?? (!!s0.liveSnapshot && machineChapter(s0.liveSnapshot) === s0.activeCh);
  set({ liveBusy: what });
  try {
    const r = await fn();
    const ok = typeof opts.ok === "function" ? opts.ok(r) : opts.ok;
    if (ok) get().showToast(ok);
    return r;
  } catch (e) {
    get().showToast(`${what}失败：${errText(e)}`);
    return null;
  } finally {
    set({ liveBusy: null });
    get().refreshLive({ follow });
  }
}

/** Live：动作前检查此刻能不能做这一步，不能就说清楚状态机在哪、为什么不行 */
function liveBlocked(get: StoreGet, ok: (g: LiveGate) => boolean, what: string): boolean {
  const s = get();
  const g = currentLiveGate(s);
  if (ok(g)) return false;
  if (g.busy) {
    s.showToast(`后端正在处理（${s.liveRunner.stage || "推进状态机"}），等它停下再${what}`);
  } else if (!g.atMachine) {
    s.showToast(`只能对状态机正在处理的章${what}：现在是第 ${g.machineCh} 章 · ${g.state}`);
  } else {
    s.showToast(`第 ${s.activeCh} 章现在是 ${g.state}，这一步不能${what}`);
  }
  return true;
}

/** Live：接管审阅只在导入流水线跑完、状态机停在 AWAIT_ONBOARD 时能做（导入在后台跑时确认会从半成品开写） */
function onboardBlocked(get: StoreGet, what: string): boolean {
  const s = get();
  const st = s.liveSnapshot?.machine.state;
  if (s.liveRunner.running) {
    s.showToast(`后端正在处理（${s.liveRunner.stage || "导入流水线"}），等它停下再${what}`);
    return true;
  }
  if (st !== "AWAIT_ONBOARD") {
    s.showToast(`状态机现在是 ${st}，不在接管审阅点，不能${what}`);
    return true;
  }
  return false;
}

/** Router 任务在后台跑：轮询到它结束（done / failed），切回离线或超时就放弃 */
async function waitTask(get: StoreGet, taskId: number, timeoutMs = 15 * 60_000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    await new Promise((r) => setTimeout(r, 1500));
    if (get().dataSourceMode !== "live") return null;
    const t = await studioApi.getTask(taskId).catch(() => null);
    if (t && (t.status === "done" || t.status === "failed")) return t;
  }
  return null;
}

/**
 * Live 下订阅后端 SSE：状态机（state / ch / version / note）或后台推进器一变就刷新。
 * 作者正在看状态机处理的那一章时，跟着状态机走（写完第 6 章自动翻到第 7 章）；在看别的章就留在原地。
 */
function subscribeLiveEvents(set: StoreSet, get: StoreGet) {
  liveEvents?.close();
  const es = studioApi.openEvents();
  liveEvents = es;
  let first = true;
  es.onopen = () => set({ liveStreamOk: true });
  es.onerror = () => set({ liveStreamOk: false });   // EventSource 会自己重连
  es.onmessage = (ev) => {
    if (liveEvents !== es || get().dataSourceMode !== "live") return;
    let payload: { project_id: string; machine: { state: string; ch: number; version: number | null }; runner: LiveRunner };
    try {
      payload = JSON.parse(ev.data);
    } catch {
      return;
    }
    const s = get();
    const prevRunner = s.liveRunner;
    set({ liveRunner: payload.runner, liveStreamOk: true });
    if (payload.runner.error && payload.runner.error !== prevRunner.error) {
      s.showToast(`后端执行失败：${payload.runner.error}`);
    }
    if (first) {
      first = false;   // 连上时的第一条只是现状，刚整体加载过，不用再拉
      const m = s.liveSnapshot?.machine;
      if (m && m.state === payload.machine.state && m.ch === payload.machine.ch && m.version === payload.machine.version) {
        return;
      }
    }
    const was = s.liveSnapshot;
    const follow = payload.project_id !== s.activeBookId || !was || s.activeCh === machineChapter(was);
    s.refreshLive({ follow });
  };
}

export const useStudioStore = create<StudioState>((set, get) => {
  const initialSnaps = buildInitialSnapshots();
  const z0 = initialSnaps.zhushuang;

  return {
    activeBookId: z0.id,
    genreTag: z0.genreTag,
    bookshelf: summarizeBookshelf(initialSnaps),
    bookSnapshots: initialSnaps,
    launcherOpen: false,
    launcherInitialMode: "continue",
    exportModalOpen: false,
    onboardInfo: z0.onboardInfo,

    dataSourceMode: "mock",
    liveApiUrl: studioApi.baseUrl,   // NEXT_PUBLIC_STUDIO_API_URL，默认 http://127.0.0.1:8765
    liveConnected: false,
    liveSnapshot: null,
    chapterSeq: {},
    mockBookIdBeforeLive: null,
    liveRunner: { running: false, stage: "", error: null },
    liveStreamOk: false,
    liveBusy: null,
    livePlanDirty: null,
    workspaceMode: "writer",
    zenMode: false,
    gateMode: "gated",
    canonRejectReasons: {},
    centerView: z0.centerView,
    rightTab: "artifacts",
    activePreset: "ch6-review",
    toastMessage: null,

    bookTitle: z0.bookTitle,
    nChapters: z0.nChapters,
    activeCh: z0.activeCh,
    activeVersionLabel: z0.activeVersionLabel,
    machineState: z0.machineState,
    machineNote: z0.machineNote,
    pipelineStage: z0.pipelineStage,
    manuscriptMode: z0.manuscriptMode,
    spentChars: z0.spentChars,
    llmCalls: z0.llmCalls,
    sessionsCount: z0.sessionsCount,

    styleAssets: deepClone(DEFAULT_STYLE_ASSETS),
    embedConfigured: false,

    bible: z0.bible,
    bibleApproved: z0.bibleApproved,
    outline: z0.outline,
    outlineApproved: z0.outlineApproved,
    styleProfile: z0.styleProfile,
    entities: z0.entities,
    worldRules: z0.worldRules,
    threads: z0.threads,
    threadEvents: z0.threadEvents,
    deltas: z0.deltas,
    facts: z0.facts,
    notes: z0.notes,
    chapters: z0.chapters,
    versionsMap: z0.versionsMap,

    baseParagraphs: z0.baseParagraphs,
    workingParagraphs: z0.workingParagraphs,
    activeScenes: z0.activeScenes,
    activeIssues: z0.activeIssues,
    issueChoices: z0.issueChoices,
    beatAnnotations: z0.beatAnnotations,
    activeExtraction: z0.activeExtraction,
    canonCheckedKeys: z0.canonCheckedKeys,
    canonCommittedChs: z0.canonCommittedChs,
    activeContextPack: z0.activeContextPack,

    highlightedPid: "p006-003",
    focusedIssueId: 43,
    pinnedEntityIds: z0.pinnedEntityIds,
    knowledgeSliderCh: z0.knowledgeSliderCh,
    knowledgeSelectedKind: "all",
    selectedEntityId: "c_shenyan",

    copilotMessages: deepClone(INITIAL_COPILOT_MESSAGES),

    showToast: (msg: string) => {
      set({ toastMessage: msg });
      setTimeout(() => {
        if (get().toastMessage === msg) {
          set({ toastMessage: null });
        }
      }, 3600);
    },

    switchBook: (bookId: string) => {
      const s = get();
      if (bookId === s.activeBookId) return;
      if (s.dataSourceMode === "live") {
        if (!confirmDropEdits(s)) return;
        studioApi
          .selectProject(bookId)
          .then(() => get().hydrateLive())
          .then(() => get().showToast(`已切换到后端工程：《${get().bookTitle}》`))
          .catch((e) => get().showToast(`切换工程失败：${e instanceof Error ? e.message : "后端未响应"}`));
        return;
      }
      const savedSnaps = {
        ...s.bookSnapshots,
        [s.activeBookId]: captureCurrentSnapshot(s),
      };
      const target = savedSnaps[bookId];
      if (!target) return;

      set({
        bookSnapshots: savedSnaps,
        bookshelf: summarizeBookshelf(savedSnaps),
        ...snapshotFields(target),
        selectedEntityId: target.entities[0]?.id || null,
        highlightedPid: null,
        focusedIssueId: null,
      });
      get().showToast(`已切换小说：《${target.bookTitle}》`);
    },

    openLauncher: (mode = "continue") => set({ launcherOpen: true, launcherInitialMode: mode }),
    closeLauncher: () => set({ launcherOpen: false }),
    setExportModalOpen: (open) => set({ exportModalOpen: open }),

    createNewNovelFromIdea: async ({ title, idea, nChapters, styleAssetId }) => {
      const s = get();
      const bookTitle = (title || "未命名新书").trim().replace(/^《|》$/g, "");
      const bookId = `book_${Date.now().toString(36)}`;

      if (s.dataSourceMode === "live") {
        // 后端建好工程就切过去，并在后台让 Architect 写设定集；界面整体换成新工程，不在本地拼假设定
        if (!confirmDropEdits(s)) return;
        try {
          const res = await studioApi.createProject({
            title: bookTitle,
            idea,
            n_chapters: nChapters,
            style_asset_id: styleAssetId || null,
          });
          set({ launcherOpen: false });
          await get().hydrateLive();
          get().showToast(`已在后端创建《${bookTitle}》（工程 ${res.project_id}），Architect 正在后台写设定集`);
        } catch (e) {
          get().showToast(`创建工程失败：${errText(e)}`);
        }
        return;
      }

      const bible: BiblePlan = {
        title: bookTitle,
        premise: idea.trim(),
        realms: ["初境", "通脉", "凝神", "宗师"],
        entities: [
          { id: "c_protagonist", kind: "character", name: "主角", aliases: [], tier: "main" },
          { id: "c_ally", kind: "character", name: "同行搭档", aliases: [], tier: "main" },
          { id: "l_start_city", kind: "location", name: "开篇主城", aliases: [], tier: "main" },
          { id: "i_key_relic", kind: "item", name: "核心信物", aliases: [], tier: "main" },
          { id: "f_main_faction", kind: "faction", name: "核心势力", aliases: [], tier: "main" },
        ],
        initial: [
          { entity: "c_protagonist", slot: "位置", value: "l_start_city" },
          { entity: "c_protagonist", slot: "生死", value: "存活" },
          { entity: "c_protagonist", slot: "目标", value: idea.trim().slice(0, 40) },
        ],
        threads: [
          { id: "th_core_mystery", title: "核心身世与信物之谜", plant_ch: 1, payoff_ch: Math.min(nChapters, 10) },
        ],
        rules: [{ kind: "world", key: "核心法则", value: "围绕开书创意设定的世界底层约束" }],
      };

      const entities: Entity[] = bible.entities.map((e) => ({
        id: e.id,
        kind: e.kind,
        name: e.name,
        aliases: e.aliases || [],
        tier: e.tier || "main",
        first_ch: 0,
        status: "active",
      }));

      const deltas: Delta[] = [
        { id: 1, ch: 0, version: null, entity: "c_protagonist", slot: "位置", key: "", op: "set", value: "l_start_city", days: null, quote: null, pid: null, source: "bible", void: 0 },
        { id: 2, ch: 0, version: null, entity: "c_protagonist", slot: "生死", key: "", op: "set", value: "存活", days: null, quote: null, pid: null, source: "bible", void: 0 },
        { id: 3, ch: 0, version: null, entity: "c_protagonist", slot: "目标", key: "", op: "set", value: idea.trim().slice(0, 40), days: null, quote: null, pid: null, source: "bible", void: 0 },
      ];
      const facts = replayFactsFromDeltas(entities, deltas);

      const outline: OutlinePlan = {
        chapters: Array.from({ length: nChapters }, (_, idx) => {
          const ch = idx + 1;
          const act = ch <= Math.ceil(nChapters / 3) ? "第一幕·起势" : ch <= Math.ceil((nChapters * 2) / 3) ? "第二幕·破局" : "第三幕·终章";
          return {
            ch,
            act,
            title: ch === 1 ? "风起之夜" : ch === 2 ? "初露端倪" : `第${ch}章推进`,
            summary:
              ch === 1
                ? `围绕「${idea.trim().slice(0, 36)}」展开开篇冲突，主角在开篇主城意外触发核心信物线索。`
                : `承接前文局势，推进《${bookTitle}》第 ${ch} 章人物博弈与主线伏笔。`,
          };
        }),
      };

      const chapters: ChapterMeta[] = outline.chapters.map((oc) => ({
        ch: oc.ch,
        current: null,
        final: false,
        story_day: null,
        summary: null,
        title: oc.title || `第${oc.ch}章`,
        act: oc.act || "",
        outline_summary: oc.summary,
        plan:
          oc.ch === 1
            ? synthesizePlanForChapter(1, oc.summary, entities, bible.threads, 0)
            : null,
        plan_approved: false,
        context_pack: [
          { name: "本章细纲", chars: 840, truncated: false },
          { name: "登场实体当前状态", chars: 620, truncated: false },
          { name: "世界规则", chars: 260, truncated: false },
        ],
      }));

      const chosenStyleAsset = styleAssetId
        ? s.styleAssets.find((a) => a.id === styleAssetId)
        : undefined;
      const initialStyleProfile = chosenStyleAsset
        ? assetToStyleProfile(chosenStyleAsset, entities)
        : deepClone(ZHUSHUANG_STYLE);

      const newSnap: BookSnapshot = {
        id: bookId,
        bookTitle,
        genreTag: chosenStyleAsset ? `模仿：${chosenStyleAsset.name.split("·")[0].trim()}` : "原创开书 · 待审圣经",
        nChapters,
        activeCh: 1,
        activeVersionLabel: "待开写",
        machineState: "AWAIT_BIBLE",
        machineNote: chosenStyleAsset
          ? `已挂载全局文风卡「${chosenStyleAsset.name}」，批准世界圣经后将自动适配角色口吻并按其章法推进粗纲`
          : "Story Architect 已根据你的灵感生成《世界圣经》与《全书粗纲》，批准后即可进入第 1 章规划与写作",
        pipelineStage: "plan",
        manuscriptMode: "prose",
        centerView: "bible",
        spentChars: 12_400,
        llmCalls: 2,
        sessionsCount: 2,
        onboardInfo: null,
        bible,
        bibleApproved: false,
        outline,
        outlineApproved: false,
        styleProfile: initialStyleProfile,
        entities,
        worldRules: [{ kind: "world", key: "核心法则", value: "围绕开书创意设定的世界底层约束", rank: 0 }],
        threads: bible.threads,
        threadEvents: [],
        deltas,
        facts,
        notes: [],
        chapters,
        versionsMap: {},
        baseParagraphs: [],
        workingParagraphs: [],
        activeScenes: chapters[0]?.plan?.scenes || [],
        activeIssues: [],
        issueChoices: {},
        beatAnnotations: {},
        activeExtraction: null,
        canonCheckedKeys: {},
        canonCommittedChs: [],
        activeContextPack: chapters[0]?.context_pack || [],
        pinnedEntityIds: ["c_protagonist", "l_start_city", "i_key_relic"],
        knowledgeSliderCh: 0,
      };

      const savedSnaps = {
        ...s.bookSnapshots,
        [s.activeBookId]: captureCurrentSnapshot(s),
        [bookId]: newSnap,
      };

      set({
        launcherOpen: false,
        bookSnapshots: savedSnaps,
        bookshelf: summarizeBookshelf(savedSnaps),
      });
      get().switchBook(bookId);
      get().showToast(`已创建新书《${bookTitle}》！请先审阅并批准世界圣经`);
    },

    importContinuationNovel: async ({
      mode,
      title,
      files,
      manuscriptText,
      manuscriptPath,
      outlineText,
      outlinePath,
      prompt,
      totalChapters,
      styleAssetId,
      blendStyle = true,
    }) => {
      const s = get();

      if (s.dataSourceMode === "live") {
        if (!confirmDropEdits(s)) return;
        try {
          const res = await studioApi.importProject({
            title,
            manuscript_files: files.length ? files : undefined,
            manuscript_text: manuscriptText || undefined,
            manuscript_path: manuscriptPath || undefined,
            outline_text: outlineText || undefined,
            outline_path: outlinePath || undefined,
            prompt,
            total_chapters: totalChapters,
            style_asset_id: styleAssetId || null,
            blend_style: blendStyle,
          });
          set({ launcherOpen: false });
          await get().hydrateLive();
          get().showToast(`已在后端建立工程 ${res.project_id}：导入、抽取与文风蒸馏在后台进行，完成后停在接管审阅`);
        } catch (e) {
          get().showToast(`导入失败：${errText(e)}`);
        }
        return;
      }

      // Parse real chapters from uploaded files or pasted text!
      const parsed =
        files.length > 0
          ? parseMultipleChapterFiles(files)
          : manuscriptText.trim()
          ? parseManuscriptText(manuscriptText, title || "导入残稿")
          : { bookTitle: title || "提纲构思新书", chapters: [], totalChars: 0 };

      const K = parsed.chapters.length;
      const finalTitle = (title || parsed.bookTitle || "续写新书").trim().replace(/^《|》$/g, "");
      const targetTotal = Math.max(K + 6, totalChapters || (K > 0 ? K + 12 : 20));
      const startCh = K > 0 ? K + 1 : 1;

      const metrics = analyzeStyleMetrics(parsed.chapters);
      const rawExemplars = pickStyleExemplars(parsed.chapters);
      const kindMap: Record<string, string> = {
        dialogue: "原稿对话范例",
        action: "原稿动作范例",
        atmosphere: "原稿氛围范例",
      };

      const distilledStyle: StyleProfile = {
        pov:
          metrics.pov === "first"
            ? "第一人称「我」主视角（由代码统计自动识别）"
            : "第三人称视角叙事（由代码统计自动识别）",
        quoteStyle: metrics.quote_style === "「」" ? "「……」" : "“……”",
        avgParaChars: metrics.avg_para_chars,
        shortParaRatio: metrics.short_para_ratio,
        dialogueRatio: metrics.dialogue_ratio,
        narrativeVoice:
          prompt.trim() ||
          "严格贴合已导入原稿的用词冷暖、句式呼吸与叙事克制度，杜绝网文套话。",
        pacingHabit: `原稿共统计 ${metrics.para_count} 段，均段长 ${metrics.avg_para_chars} 字，短段占比 ${Math.round(
          metrics.short_para_ratio * 100
        )}%，含对话段占比 ${Math.round(metrics.dialogue_ratio * 100)}%。`,
        bannedWords: ["恐怖如斯", "嘴角勾起邪笑", "倒吸一口凉气"],
        characterVoices: [
          {
            entity: "c_lead",
            name: metrics.pov === "first" ? "主角（我）" : "核心主角",
            voice: "延续原稿人物说话短促克制的口吻与称谓习惯。",
          },
        ],
        exemplars:
          rawExemplars.length > 0
            ? rawExemplars.map((ex) => ({
                ch: ex.ch,
                kind: kindMap[ex.kind] || "原稿范例",
                text: ex.text,
              }))
            : [
                {
                  ch: 1,
                  kind: "提纲基调锚点",
                  text: outlineText.slice(0, 140) || "按提纲手稿设定的叙事基调开篇。",
                },
              ],
      };

      const entities: Entity[] = [
        {
          id: "c_lead",
          kind: "character",
          name: metrics.pov === "first" ? "我（主视角）" : "核心主角",
          aliases: [],
          tier: "main",
          first_ch: 1,
          status: "active",
        },
        {
          id: "c_key_npc",
          kind: "character",
          name: "关键对手/同行人",
          aliases: [],
          tier: "main",
          first_ch: 1,
          status: "active",
        },
        {
          id: "l_main_stage",
          kind: "location",
          name: "当前核心场景",
          aliases: [],
          tier: "main",
          first_ch: 1,
          status: "active",
        },
      ];

      const threads: Thread[] = [
        {
          id: "th_cutoff_hook",
          title: K > 0 ? `第 ${K} 章原稿结尾未完悬念回收` : "提纲主线核心伏笔",
          plant_ch: Math.max(1, K),
          payoff_ch: Math.min(targetTotal, startCh + 5),
        },
      ];

      const bible: BiblePlan = {
        title: finalTitle,
        premise:
          (outlineText.trim().slice(0, 180) ||
            parsed.chapters[0]?.paragraphs[0]?.slice(0, 160) ||
            prompt.trim() ||
            `《${finalTitle}》导入接管工程`) +
          (mode === "manuscript+outline" ? "（原提纲与已写残稿冲突处已严格以残稿既成事实为准）" : ""),
        realms: [],
        entities: entities.map((e) => ({ id: e.id, kind: e.kind, name: e.name, tier: e.tier })),
        initial: [
          { entity: "c_lead", slot: "位置", value: "l_main_stage" },
          { entity: "c_lead", slot: "生死", value: "存活" },
        ],
        threads,
        rules: [],
      };

      const versionsMap: Record<string, VersionBundle> = {};
      parsed.chapters.forEach((pc) => {
        const paras: Paragraph[] = pc.paragraphs.map((txt, idx) => ({
          seq: idx,
          pid: `p${String(pc.ch).padStart(3, "0")}-${String(idx + 1).padStart(3, "0")}`,
          scene: "s1",
          text: txt,
        }));
        versionsMap[String(pc.ch)] = {
          meta: {
            id: pc.ch,
            ch: pc.ch,
            parent: null,
            actor: "import",
            reason: "manuscript",
            created_at: Date.now() / 1000,
          },
          paragraphs: paras,
          scenes: [{ id: "s1", location: "l_main_stage", characters: ["c_lead"] }],
          issues: [],
          extraction: null,
          context_pack: [],
        };
      });

      const outlineLines = outlineText
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter((l) => l.length >= 6);

      const outlineChapters = Array.from({ length: targetTotal }, (_, idx) => {
        const ch = idx + 1;
        if (ch <= K) {
          const pc = parsed.chapters[ch - 1];
          return {
            ch,
            act: "已导入定稿原稿",
            title: pc.title || `第${ch}章`,
            summary: (pc.paragraphs[0] || "").slice(0, 72) + "……",
          };
        }
        const offset = ch - K - 1;
        const hintLine = outlineLines[offset] || "";
        return {
          ch,
          act: "续写规划卷",
          title: `续写第 ${ch} 章`,
          summary:
            hintLine ||
            `紧接第 ${K} 章断点状态与伏笔，推进第 ${ch} 章剧情${
              prompt.trim() ? `（遵循偏好：${prompt.trim().slice(0, 28)}）` : ""
            }。`,
        };
      });

      const chapters: ChapterMeta[] = outlineChapters.map((oc) => ({
        ch: oc.ch,
        current: oc.ch <= K ? oc.ch : null,
        final: oc.ch <= K,
        story_day: oc.ch <= K ? oc.ch : null,
        summary: oc.ch <= K ? oc.summary : null,
        title: oc.title,
        act: oc.act,
        outline_summary: oc.summary,
        plan:
          oc.ch === startCh
            ? synthesizePlanForChapter(startCh, oc.summary, entities, threads, K)
            : null,
        plan_approved: oc.ch <= K,
        context_pack: [
          { name: "本章细纲", chars: 920, truncated: false },
          { name: "登场实体断点状态", chars: 880, truncated: false },
          { name: "原稿文风与口吻蒸馏锚点", chars: 1380, truncated: false },
          { name: "上一章原稿结尾衔接", chars: 600, truncated: false },
        ],
      }));

      const lastImportedPara =
        K > 0
          ? parsed.chapters[K - 1].paragraphs[parsed.chapters[K - 1].paragraphs.length - 1] || ""
          : "";
      const deltas: Delta[] = [
        {
          id: 1,
          ch: K,
          version: K || null,
          entity: "c_lead",
          slot: "位置",
          key: "",
          op: "set",
          value: "l_main_stage",
          days: null,
          quote: lastImportedPara.slice(0, 26) || null,
          pid: K > 0 ? `p${String(K).padStart(3, "0")}-001` : null,
          source: K > 0 ? "extract" : "bible",
          void: 0,
        },
        {
          id: 2,
          ch: K,
          version: K || null,
          entity: "c_lead",
          slot: "目标",
          key: "",
          op: "set",
          value: prompt.trim() || `承接第 ${K} 章末尾悬念继续推进主线`,
          days: null,
          quote: lastImportedPara.slice(0, 26) || null,
          pid: null,
          source: K > 0 ? "extract" : "bible",
          void: 0,
        },
      ];
      const facts = replayFactsFromDeltas(entities, deltas);

      const bookId = `import_${Date.now().toString(36)}`;
      const chosenExtAsset = styleAssetId
        ? s.styleAssets.find((a) => a.id === styleAssetId)
        : undefined;
      const finalDistilledStyle: StyleProfile = chosenExtAsset
        ? assetToStyleProfile(
            chosenExtAsset,
            entities,
            distilledStyle,
            K > 0 ? blendStyle : false
          )
        : {
            ...distilledStyle,
            sourceKind: "manuscript",
            assetName: "原稿自蒸馏文风",
            structuralCraft: "延续原稿开场节奏与章末留白悬念习惯。",
          };

      const onboardInfo: OnboardInfo = {
        mode,
        writtenCh: K,
        startCh,
        nChapters: targetTotal,
        prompt: prompt.trim(),
        approved: false,
        lastUpdatedTargets: [],
        styleAssetId: styleAssetId || null,
        blendStyle: Boolean(styleAssetId && K > 0 && blendStyle),
      };

      const newSnap: BookSnapshot = {
        id: bookId,
        bookTitle: finalTitle,
        genreTag:
          mode === "manuscript+outline"
            ? `残稿+提纲续写 (${K}/${targetTotal}章)`
            : mode === "manuscript"
            ? `残稿续写 (${K}/${targetTotal}章)`
            : `提纲开书 (0/${targetTotal}章)`,
        nChapters: targetTotal,
        activeCh: startCh,
        activeVersionLabel: "待接管确认",
        machineState: "AWAIT_ONBOARD",
        machineNote:
          K > 0
            ? `已导入前 ${K} 章原稿（共 ${parsed.totalChars.toLocaleString()} 字），完成设定还原、文风蒸馏与第 ${startCh}–${targetTotal} 章续写规划`
            : `已按提纲手稿完成设定集与第 1–${targetTotal} 章粗纲构思，请审阅接管报告`,
        pipelineStage: "plan",
        manuscriptMode: "prose",
        centerView: "onboard",
        spentChars: parsed.totalChars + 18_600,
        llmCalls: K + 4,
        sessionsCount: 4,
        onboardInfo,
        bible,
        bibleApproved: true,
        outline: { chapters: outlineChapters },
        outlineApproved: false,
        styleProfile: finalDistilledStyle,
        entities,
        worldRules: [],
        threads,
        threadEvents:
          K > 0
            ? [{ id: 1, thread: "th_cutoff_hook", ch: K, version: K, kind: "plant", quote: "（原稿已埋设）" }]
            : [],
        deltas,
        facts,
        notes: [],
        chapters,
        versionsMap,
        baseParagraphs: [],
        workingParagraphs: [],
        activeScenes: chapters[startCh - 1]?.plan?.scenes || [],
        activeIssues: [],
        issueChoices: {},
        beatAnnotations: {},
        activeExtraction: null,
        canonCheckedKeys: {},
        canonCommittedChs: Array.from({ length: K }, (_, i) => i + 1),
        activeContextPack: chapters[startCh - 1]?.context_pack || [],
        pinnedEntityIds: ["c_lead", "l_main_stage"],
        knowledgeSliderCh: K,
      };

      const savedSnaps = {
        ...s.bookSnapshots,
        [s.activeBookId]: captureCurrentSnapshot(s),
        [bookId]: newSnap,
      };

      set({
        launcherOpen: false,
        bookSnapshots: savedSnaps,
        bookshelf: summarizeBookshelf(savedSnaps),
      });
      get().switchBook(bookId);
      get().showToast(
        K > 0
          ? `导入成功！已解析锁定前 ${K} 章原稿并生成续写接管审阅报告`
          : "提纲重构思完成！请审阅接管报告"
      );
    },

    reviseOnboardPlan: (feedback: string) => {
      if (!feedback.trim()) return;
      const s = get();
      if (!s.onboardInfo) return;

      if (s.dataSourceMode === "live") {
        if (onboardBlocked(get, "按意见修订")) return;
        const label: Record<string, string> = { bible: "设定集", style: "文风口吻", outline: "后续粗纲" };
        void liveCall(set, get, "按意见修订接管方案", () => studioApi.revisePlan("onboard", feedback), {
          ok: (r) => {
            // 后端按意见路由到要重修的几块（bible / style / outline）：页面上把这几块标成「刚刚已按意见更新」
            const targets = Array.isArray(r.updated) ? (r.updated as string[]) : [];
            const cur = get().onboardInfo;
            if (cur) set({ onboardInfo: { ...cur, lastUpdatedTargets: targets } });
            return `已按意见重修：${targets.map((t) => label[t] || t).join("、") || "后续粗纲"}，请重新审阅`;
          },
        });
        return;
      }

      const targets: string[] = [];
      if (/人称|第一人称|第三人称|口吻|文风|腔调|禁用词|短句|节奏/.test(feedback)) {
        targets.push("style");
      }
      if (/设定|境界|人物|角色|地点|规则|伏笔|伤势|身份/.test(feedback)) {
        targets.push("bible");
      }
      if (/粗纲|大纲|后续|第\s*\d+\s*章|剧情|走向|提前|推迟/.test(feedback) || targets.length === 0) {
        targets.push("outline");
      }

      let nextBible = s.bible;
      let nextStyle = s.styleProfile;
      let nextOutline = s.outline;
      let nextChapters = s.chapters;

      if (targets.includes("bible")) {
        nextBible = {
          ...s.bible,
          premise: `${s.bible.premise} 【接管修订：${feedback.trim()}】`,
        };
      }
      if (targets.includes("style")) {
        const nextPov = feedback.includes("第一人称")
          ? "第一人称「我」主视角（按作者意见切换）"
          : feedback.includes("第三人称")
          ? "第三人称视角叙事（按作者意见切换）"
          : s.styleProfile.pov;
        nextStyle = {
          ...s.styleProfile,
          pov: nextPov,
          narrativeVoice: `${s.styleProfile.narrativeVoice} 【按意见微调：${feedback.trim()}】`,
        };
      }
      if (targets.includes("outline")) {
        const startCh = s.onboardInfo.startCh;
        const updatedChs = s.outline.chapters.map((c) =>
          c.ch === startCh
            ? { ...c, summary: `${c.summary}（按作者接管意见调整：${feedback.trim()}）` }
            : c
        );
        nextOutline = { chapters: updatedChs };
        nextChapters = s.chapters.map((c) =>
          c.ch === startCh
            ? { ...c, outline_summary: `${c.outline_summary}（按作者意见调整：${feedback.trim()}）` }
            : c
        );
      }

      const labelMap: Record<string, string> = {
        bible: "设定集与伏笔",
        style: "文风与角色口吻卡",
        outline: "后续续写粗纲",
      };

      set({
        bible: nextBible,
        styleProfile: nextStyle,
        outline: nextOutline,
        chapters: nextChapters,
        onboardInfo: { ...s.onboardInfo, lastUpdatedTargets: targets },
        spentChars: s.spentChars + 5400,
        llmCalls: s.llmCalls + targets.length,
      });
      get().showToast(`已定向路由更新：【${targets.map((t) => labelMap[t]).join("、")}】（前 ${s.onboardInfo.writtenCh} 章原稿锁定未动）`);
    },

    approveOnboardAndStart: () => {
      const s = get();
      const startCh = s.onboardInfo?.startCh || 1;
      if (s.dataSourceMode === "live") {
        if (onboardBlocked(get, "确认接管")) return;
        void liveCall(
          set,
          get,
          "确认接管",
          async () => {
            await studioApi.approvePlan("onboard");
            return studioApi.runnerStep("until_gate");
          },
          {
            // 暂停中：确认已记下，但推进器一启动就会停，要等作者点「继续」
            ok: () =>
              get().liveSnapshot?.paused
                ? `已确认接管；后台推进处于暂停，点顶栏「继续」后开始规划第 ${startCh} 章`
                : `已确认接管，后端开始规划第 ${startCh} 章`,
            follow: true,
          }
        );
        return;
      }

      const targetMeta = s.chapters.find((c) => c.ch === startCh);
      const ensuredPlan =
        targetMeta?.plan ||
        synthesizePlanForChapter(
          startCh,
          targetMeta?.outline_summary || "",
          s.entities,
          s.threads,
          s.onboardInfo?.writtenCh || 0
        );

      const nextChapters = s.chapters.map((c) =>
        c.ch === startCh ? { ...c, plan: ensuredPlan, plan_approved: false } : c
      );

      set({
        onboardInfo: s.onboardInfo ? { ...s.onboardInfo, approved: true } : null,
        bibleApproved: true,
        outlineApproved: true,
        chapters: nextChapters,
        activeCh: startCh,
        workspaceMode: "writer",
        centerView: "chapter",
        pipelineStage: "plan",
        manuscriptMode: "prose",
        machineState: "AWAIT_CH_PLAN",
        machineNote: `接管已确认！已紧接第 ${Math.max(0, startCh - 1)} 章断点生成第 ${startCh} 章滚动细纲，请审阅或编辑节拍`,
        baseParagraphs: [],
        workingParagraphs: [],
        activeScenes: ensuredPlan.scenes,
        activeIssues: [],
        activeExtraction: null,
        activeVersionLabel: "续写新章 · 待开写",
      });
      get().showToast(`已确认接管！正式进入第 ${startCh} 章《${targetMeta?.title || ""}》第一阶段：规划`);
    },

    loadPreset: (preset: DemoPresetId) => {
      if (get().dataSourceMode === "live") {
        get().showToast("演示预设只在离线演示里可用；Live 模式显示的是后端书库的真实进度");
        return;
      }
      if (get().activeBookId !== "zhushuang") {
        get().switchBook("zhushuang");
      }
      const fresh = buildCh6CuratedState();
      const defaultChoices: Record<number, "approve" | "alt" | "ignore"> = {};
      for (const iss of fresh.activeIssues) {
        if (iss.status === "open" && iss.action !== "drop" && iss.action !== "none") {
          defaultChoices[iss.id] = "approve";
        }
      }

      if (preset === "ch6-review") {
        set({
          activePreset: preset,
          workspaceMode: "writer",
          centerView: "chapter",
          rightTab: "artifacts",
          activeCh: 6,
          activeVersionLabel: "v14 (对比初稿 v13)",
          machineState: "AWAIT_HUMAN",
          machineNote: "Editor 检出牧千秋闭死关硬伤、药膏天数冲突及老周旧身份设定拍板",
          pipelineStage: "review",
          manuscriptMode: "diff",
          chapters: fresh.chapters,
          entities: fresh.entities,
          deltas: fresh.deltas,
          facts: fresh.facts,
          threadEvents: fresh.threadEvents,
          notes: fresh.notes,
          baseParagraphs: fresh.baseParagraphs,
          workingParagraphs: fresh.workingParagraphs,
          activeScenes: fresh.activeScenes,
          activeIssues: fresh.activeIssues,
          issueChoices: defaultChoices,
          activeExtraction: fresh.activeExtraction,
          canonCheckedKeys: buildDefaultCanonChecks(fresh.activeExtraction),
          canonCommittedChs: [1, 2, 3, 4, 5],
          knowledgeSliderCh: 5,
          highlightedPid: "p006-003",
          focusedIssueId: 43,
        });
        get().showToast("已切换至：第 6 章《坐化的消息》审校与分句 Diff 闭环");
        return;
      }

      if (preset === "ch6-plan") {
        set({
          activePreset: preset,
          workspaceMode: "writer",
          centerView: "chapter",
          rightTab: "artifacts",
          gateMode: "gated",
          activeCh: 6,
          activeVersionLabel: "待生成初稿",
          machineState: "AWAIT_CH_PLAN",
          machineNote: "等待作者审阅或编辑第 6 章滚动细纲",
          pipelineStage: "plan",
          manuscriptMode: "prose",
          chapters: fresh.chapters,
          entities: fresh.entities,
          deltas: fresh.deltas,
          facts: fresh.facts,
          threadEvents: fresh.threadEvents,
          notes: fresh.notes,
          baseParagraphs: [],
          workingParagraphs: [],
          activeScenes: fresh.activeScenes,
          activeIssues: fresh.activeIssues,
          issueChoices: defaultChoices,
          activeExtraction: fresh.activeExtraction,
          canonCheckedKeys: buildDefaultCanonChecks(fresh.activeExtraction),
          canonCommittedChs: [1, 2, 3, 4, 5],
          knowledgeSliderCh: 5,
          highlightedPid: null,
          focusedIssueId: null,
        });
        get().showToast("已切换至：第 6 章「1. 规划」起点，可体验从规划→写稿→审校→回灌→开启第7章全流程");
        return;
      }

      if (preset === "ch6-canon") {
        const v16 = deepClone(DATASET.versions["16"]);
        set({
          activePreset: preset,
          workspaceMode: "writer",
          centerView: "chapter",
          rightTab: "artifacts",
          gateMode: "gated",
          activeCh: 6,
          activeVersionLabel: "v16 (终审通过待回灌)",
          machineState: "AWAIT_EXTRACT",
          machineNote: "第 6 章正文已通过复检，请勾选确认抽取出的 16 条状态增量与 4 条伏笔事件写入设定库",
          pipelineStage: "canon",
          manuscriptMode: "prose",
          chapters: fresh.chapters,
          entities: fresh.entities,
          deltas: fresh.deltas,
          facts: fresh.facts,
          threadEvents: fresh.threadEvents,
          notes: fresh.notes,
          baseParagraphs: v16.paragraphs,
          workingParagraphs: v16.paragraphs,
          activeScenes: v16.scenes,
          activeIssues: fresh.activeIssues.map((i) => ({
            ...i,
            status: i.status === "dropped" ? "dropped" : "fixed",
          })),
          activeExtraction: fresh.activeExtraction,
          canonCheckedKeys: buildDefaultCanonChecks(fresh.activeExtraction),
          canonCommittedChs: [1, 2, 3, 4, 5],
          knowledgeSliderCh: 5,
          highlightedPid: "p006-005",
          focusedIssueId: null,
        });
        get().showToast("已切换至：第 6 章「4. 回灌」关卡");
        return;
      }

      if (preset === "ch30-finale") {
        const allChs = deepClone(DATASET.chapters).map((c) => ({
          ...c,
          final: c.ch < 30,
          plan_approved: true,
        }));
        const v106 = deepClone(DATASET.versions["106"]);
        const v107 = deepClone(DATASET.versions["107"]);
        const v108 = deepClone(DATASET.versions["108"]);
        const allDeltas29 = deepClone(DATASET.deltas).filter((d) => d.ch <= 29);
        const ents = deepClone(DATASET.entities);
        const facts29 = replayFactsFromDeltas(ents, allDeltas29);
        const open107 = v107.issues.map((i) => ({ ...i, status: "open" as const, ruling: null }));
        const ch30Choices: Record<number, "approve" | "alt" | "ignore"> = {};
        open107.forEach((i) => (ch30Choices[i.id] = "approve"));

        set({
          activePreset: preset,
          workspaceMode: "writer",
          centerView: "chapter",
          rightTab: "artifacts",
          activeCh: 30,
          activeVersionLabel: "v107 (对比 v106 · 自动修订第 2 轮)",
          machineState: "AWAIT_HUMAN",
          machineNote: "终章第 30 章：修订 2 轮后仍有 1 条认知因果链细化问题（Issue #302）",
          pipelineStage: "review",
          manuscriptMode: "diff",
          spentChars: DATASET.telemetry.spent_chars,
          llmCalls: DATASET.telemetry.llm_calls,
          sessionsCount: DATASET.telemetry.sessions,
          chapters: allChs,
          entities: ents,
          deltas: allDeltas29,
          facts: facts29,
          threadEvents: deepClone(DATASET.thread_events).filter((e) => e.ch <= 29),
          notes: deepClone(DATASET.notes).filter((n) => n.ch <= 29),
          baseParagraphs: v106.paragraphs,
          workingParagraphs: v107.paragraphs,
          activeScenes: v107.scenes,
          activeIssues: open107,
          issueChoices: ch30Choices,
          activeExtraction: v108.extraction,
          canonCheckedKeys: buildDefaultCanonChecks(v108.extraction),
          canonCommittedChs: Array.from({ length: 29 }, (_, idx) => idx + 1),
          knowledgeSliderCh: 29,
          highlightedPid: "p030-014",
          focusedIssueId: 302,
          pinnedEntityIds: ["c_shenyan", "c_yanjingtang", "c_luoqi", "i_shuanghejianhai"],
        });
        get().showToast("已解锁《逐霜》全书 1–30 章：当前聚焦第 30 章终章审阅");
        return;
      }

      if (preset === "impact-sweep") {
        const impactMsg: CopilotMessage = {
          id: "m-impact-demo",
          role: "router",
          text: "已确认执行设定修改任务 #104：作废第 4 章「洛七 · 伤势[left_wrist] = 左腕白鸦烙印」，新增人工裁定「洛七 · 伤势[right_wrist] = 右腕白鸦烙印」。已完成后续定稿章节单向扫描，检出 2 章存在设定连锁冲突，请逐章选择修复策略：",
          timestamp: "14:42",
          telemetry: {
            intent: "change_setting → impact_scan",
            slots: { entity: "c_luoqi", slot: "伤势", ch: 4, old_key: "left_wrist", key: "right_wrist" },
            latencyMs: 640,
            charsIn: 4820,
            charsOut: 390,
          },
          impactReport: {
            fromCh: 4,
            summary: "将洛七的白鸦烙印由「左腕」改为「右腕」后，共扫描已定稿章节，命中 2 处正文段落硬冲突：",
            chapters: [
              {
                ch: 4,
                title: "药棚里的烙印",
                version: 8,
                pid: "p004-009",
                quote: "洛七伸手去拨铜牌，宽袖滑下半寸，左腕内侧一道寸许长的白鸦烙印赫然渗出血珠。",
                message: "违反新裁定事实：洛七的白鸦烙印位于右腕（right_wrist），原文写成了左腕。",
                proposedPatch:
                  "洛七抬起右手去拨铜牌，宽袖滑下半寸，右腕内侧一道寸许长的白鸦烙印赫然渗出血珠。",
                decision: "auto",
              },
              {
                ch: 6,
                title: "坐化的消息",
                version: 14,
                pid: "p006-015",
                quote: "洛七立在集西歪枣树影里，左腕隔着袖子一跳一跳地烫，她把左袖口挽紧按实。",
                message: "违反新裁定事实：洛七的白鸦烙印位于右腕（right_wrist），原文仍沿用旧设定左腕。",
                proposedPatch:
                  "洛七立在集西歪枣树影里，右腕隔着袖子一跳一跳地烫，她把右袖口挽紧按实。",
                decision: "auto",
              },
            ],
          },
        };
        set({
          activePreset: preset,
          workspaceMode: "writer",
          centerView: "impact",
          rightTab: "copilot",
          copilotMessages: [...deepClone(INITIAL_COPILOT_MESSAGES), impactMsg],
        });
        get().showToast("已切换至：改设定后的跨章连锁影响分析（Impact Sweep）");
        return;
      }

      if (preset === "bible-outline") {
        set({
          activePreset: preset,
          workspaceMode: "director",
          centerView: "bible",
          rightTab: "artifacts",
        });
        get().showToast("已切换至：导演台 · 世界圣经与全书粗纲审阅");
      }
    },

    setWorkspaceMode: (mode) =>
      set((s) => ({
        workspaceMode: mode,
        centerView:
          s.centerView === "knowledge" ||
          (mode === "writer" &&
            (s.centerView === "bible" || s.centerView === "outline" || s.centerView === "style"))
            ? s.onboardInfo && !s.onboardInfo.approved
              ? "onboard"
              : "chapter"
            : s.centerView,
      })),

    toggleZenMode: () => set((s) => ({ zenMode: !s.zenMode })),

    setGateMode: (mode) => {
      const msg =
        mode === "gated"
          ? "已切到「人机协作」：当前步骤跑完后，在下一个审批点停下等你确认"
          : "已切到「自动值守」：审批点自动放行并留痕；Editor 判需作者拍板的问题仍会停下等你";
      if (get().dataSourceMode === "live") {
        // Live：不先改本地，等后端生效后刷新，开关和标签跟着 snapshot 的 preset / gates 走。
        // 以前这里按旧的二值 gate_mode 显示，后端的 classic（新工程默认）也显示成「把控」，
        // 作者想切到人机协作时开关已经是开的，只能切去自动值守（真模型实测踩到）
        void liveCall(set, get, "切换写作模式", () => studioApi.setMode({ preset: mode === "auto" ? "autopilot" : "collab" }), {
          // 切到自动时如果正停在可放行的审批点，后端会自己唤醒推进器（D32）
          ok: (r) => msg + (r.woke ? "；当前审批点已按新模式放行" : ""),
        });
        return;
      }
      set({ gateMode: mode });
      get().showToast(msg);
    },

    setLivePaused: (paused) => {
      if (get().dataSourceMode !== "live") return;
      void liveCall(set, get, paused ? "暂停" : "继续", () => studioApi.setMode({ paused }), {
        ok: (r) =>
          paused
            ? "已暂停：当前这一步做完后停下，不再往下推进"
            : r.woke
            ? "已继续，后端接着往下推进"
            : "已取消暂停；状态机停在审批点，等你处理",
      });
    },

    setCenterView: (view) => set({ centerView: view }),
    setRightTab: (tab) => set({ rightTab: tab }),
    setManuscriptMode: (mode) => set({ manuscriptMode: mode }),

    setPipelineStage: (stage) => {
      const stageStateMap: Record<PipelineStage, string> = {
        plan: "AWAIT_CH_PLAN",
        draft: "DRAFT",
        review: "AWAIT_HUMAN",
        canon: "AWAIT_EXTRACT",
      };
      if (get().dataSourceMode === "live") {
        // Live：阶段标签只是换个视角看这一章，状态机的状态以后端为准，不能在本地改
        set((s) => ({
          pipelineStage: stage,
          centerView: "chapter",
          rightTab: "artifacts",
          manuscriptMode: stage === "review" && s.manuscriptMode === "diff" ? "diff" : "prose",
        }));
        return;
      }
      set((s) => ({
        pipelineStage: stage,
        centerView: "chapter",
        rightTab: "artifacts",
        machineState: s.canonCommittedChs.includes(s.activeCh) ? "FINALIZED" : stageStateMap[stage],
        manuscriptMode:
          stage === "review" && s.baseParagraphs.length > 0 && s.workingParagraphs.length > 0
            ? "diff"
            : "prose",
      }));
    },

    selectChapter: (ch) => {
      const state = get();
      const chMeta = state.chapters.find((c) => c.ch === ch);
      if (!chMeta) return;
      if (state.dataSourceMode === "live") {
        if (ch !== state.activeCh && !confirmDropEdits(state)) return;
        get().loadLiveChapter(ch);
        return;
      }

      if (state.activeBookId === "zhushuang" && ch === 6 && state.activePreset !== "ch30-finale") {
        const fresh = buildCh6CuratedState();
        const isDone = state.canonCommittedChs.includes(6);
        set({
          activeCh: 6,
          centerView: "chapter",
          baseParagraphs: isDone ? fresh.workingParagraphs : fresh.baseParagraphs,
          workingParagraphs: fresh.workingParagraphs,
          activeScenes: fresh.activeScenes,
          activeIssues: isDone
            ? fresh.activeIssues.map((i) => ({ ...i, status: i.status === "dropped" ? "dropped" : "fixed" }))
            : fresh.activeIssues,
          activeExtraction: fresh.activeExtraction,
          canonCheckedKeys: buildDefaultCanonChecks(fresh.activeExtraction),
          activeContextPack: fresh.activeContextPack,
          activeVersionLabel: isDone ? "v16 (已定稿)" : "v14 (对比初稿 v13)",
          pipelineStage: isDone ? "canon" : "review",
          machineState: isDone ? "FINALIZED" : "AWAIT_HUMAN",
          manuscriptMode: isDone ? "prose" : "diff",
          highlightedPid: null,
          focusedIssueId: null,
        });
        return;
      }

      const vid = chMeta.current;
      const ver = vid ? state.versionsMap[String(vid)] : null;
      const parentVid = ver?.meta.parent;
      const parentVer = parentVid ? state.versionsMap[String(parentVid)] : null;
      const isFinal = state.canonCommittedChs.includes(ch) || chMeta.final;

      if (ver) {
        const ext =
          ver.extraction ||
          buildLiveExtractionFromParagraphs(
            ch,
            chMeta.title,
            ver.paragraphs,
            state.entities,
            state.threads,
            chMeta.story_day || ch
          );
        set({
          activeCh: ch,
          centerView: "chapter",
          baseParagraphs: parentVer ? deepClone(parentVer.paragraphs) : deepClone(ver.paragraphs),
          workingParagraphs: deepClone(ver.paragraphs),
          activeScenes: deepClone(ver.scenes),
          activeIssues: deepClone(ver.issues),
          activeExtraction: deepClone(ext),
          canonCheckedKeys: buildDefaultCanonChecks(ext),
          activeContextPack: ver.context_pack?.length ? ver.context_pack : chMeta.context_pack,
          activeVersionLabel: `v${ver.meta.id}${isFinal ? " (已定稿)" : " (草稿)"}`,
          pipelineStage: isFinal ? "canon" : "review",
          machineState: isFinal ? "FINALIZED" : "AWAIT_HUMAN",
          manuscriptMode: parentVer && !isFinal ? "diff" : "prose",
          highlightedPid: null,
          focusedIssueId: null,
        });
      } else {
        // Unwritten chapter -> land cleanly on Stage 1: Planning!
        set({
          activeCh: ch,
          centerView: "chapter",
          baseParagraphs: [],
          workingParagraphs: [],
          activeScenes: chMeta.plan?.scenes || [],
          activeIssues: [],
          activeExtraction: null,
          canonCheckedKeys: {},
          activeContextPack: chMeta.context_pack || [],
          activeVersionLabel: "新章节 · 待规划执笔",
          pipelineStage: "plan",
          machineState: "AWAIT_CH_PLAN",
          machineNote: `第 ${ch} 章《${chMeta.title}》尚未执笔：请先生成或审阅本章细纲，再进入写稿`,
          manuscriptMode: "prose",
          highlightedPid: null,
          focusedIssueId: null,
        });
      }
    },

    startNextChapter: () => {
      const s = get();
      if (s.dataSourceMode === "live") {
        // 后端回灌核准后会自己推进到下一章的审批点；这里只负责「去状态机所在的那一章」，停在 NEXT 时再推一把
        const g = currentLiveGate(s);
        if (!g.atMachine) {
          if (!confirmDropEdits(s)) return;
          get().loadLiveChapter(g.machineCh);
          return;
        }
        if (g.state === "DONE") {
          get().showToast("这一部已经写完，可以导出成书，或用 Router 开新的一部");
          return;
        }
        if (liveBlocked(get, (x) => x.canNext, "开启下一章")) return;
        void liveCall(set, get, "开启下一章", () => studioApi.runnerStep("until_gate"), {
          ok: "已开启下一章，Architect 正在后台写细纲",
          follow: true,
        });
        return;
      }
      const nextCh = s.activeCh + 1;
      if (nextCh > s.nChapters) {
        get().showToast(`恭喜！全书 ${s.nChapters} 章已全部定稿完结，可点击顶部导出成书`);
        return;
      }
      const nextMeta = s.chapters.find((c) => c.ch === nextCh);
      const prevDay = s.chapters.find((c) => c.ch === s.activeCh)?.story_day || s.activeCh;
      const plan =
        nextMeta?.plan ||
        synthesizePlanForChapter(
          nextCh,
          nextMeta?.outline_summary || "",
          s.entities,
          s.threads,
          prevDay
        );

      const updatedChapters = s.chapters.map((c) =>
        c.ch === nextCh ? { ...c, plan, plan_approved: false } : c
      );

      set({
        chapters: updatedChapters,
        activeCh: nextCh,
        centerView: "chapter",
        workspaceMode: "writer",
        rightTab: "artifacts",
        pipelineStage: "plan",
        manuscriptMode: "prose",
        machineState: "AWAIT_CH_PLAN",
        machineNote: `已开启第 ${nextCh} 章《${nextMeta?.title || ""}》：Story Architect 已结合第 ${s.activeCh} 章最新定稿状态生成本章细纲`,
        activeVersionLabel: "第 1 步 · 细纲规划中",
        baseParagraphs: [],
        workingParagraphs: [],
        activeScenes: plan.scenes,
        activeIssues: [],
        activeExtraction: null,
        canonCheckedKeys: {},
        highlightedPid: null,
        focusedIssueId: null,
      });
      get().showToast(`已开启第 ${nextCh} 章《${nextMeta?.title || ""}》！请先审阅或调整本章细纲`);
    },

    generateChapterPlanForActiveCh: () => {
      const s = get();
      if (s.dataSourceMode === "live") {
        if (liveBlocked(get, (g) => g.canPlan || g.canApprovePlan, "生成细纲")) return;
        const g = currentLiveGate(s);
        set({ livePlanDirty: null });
        void liveCall(
          set,
          get,
          g.canPlan ? "生成细纲" : "重新生成细纲",
          () => (g.canPlan ? studioApi.runnerStep("until_gate") : studioApi.regenerateChPlan()),
          { ok: "Architect 正在后台写本章细纲…" }
        );
        return;
      }
      const chMeta = s.chapters.find((c) => c.ch === s.activeCh);
      if (!chMeta) return;
      const prevDay = s.chapters.find((c) => c.ch === s.activeCh - 1)?.story_day || Math.max(0, s.activeCh - 1);
      const newPlan = synthesizePlanForChapter(
        s.activeCh,
        chMeta.outline_summary,
        s.entities,
        s.threads,
        prevDay
      );
      set({
        chapters: s.chapters.map((c) =>
          c.ch === s.activeCh ? { ...c, plan: newPlan, plan_approved: false } : c
        ),
        activeScenes: newPlan.scenes,
        spentChars: s.spentChars + 3800,
        llmCalls: s.llmCalls + 1,
      });
      get().showToast(`Story Architect 已结合前文时态记忆生成第 ${s.activeCh} 章滚动细纲`);
    },

    updateBeatText: (beatId, text) => {
      const s = get();
      if (s.dataSourceMode === "live") {
        if (liveBlocked(get, (g) => g.canApprovePlan, "修改细纲")) return;
        set({ livePlanDirty: s.activeCh });
      }
      set({
        chapters: s.chapters.map((c) => {
          if (c.ch !== s.activeCh || !c.plan) return c;
          return {
            ...c,
            plan: {
              ...c.plan,
              beats: c.plan.beats.map((b) => (b.id === beatId ? { ...b, text } : b)),
            },
          };
        }),
      });
    },

    addBeatToPlan: (sceneId, text) => {
      const s = get();
      const chMeta = s.chapters.find((c) => c.ch === s.activeCh);
      if (!chMeta?.plan) return;
      if (s.dataSourceMode === "live") {
        if (liveBlocked(get, (g) => g.canApprovePlan, "修改细纲")) return;
        set({ livePlanDirty: s.activeCh });
      }
      const nextIdx = chMeta.plan.beats.length + 1;
      const nextBeat = {
        id: `b${nextIdx}`,
        scene: sceneId || chMeta.plan.scenes[0]?.id || "s1",
        text: text.trim() || "新增情节推进节拍…",
        threads: [],
      };
      set({
        chapters: s.chapters.map((c) =>
          c.ch === s.activeCh && c.plan
            ? { ...c, plan: { ...c.plan, beats: [...c.plan.beats, nextBeat] } }
            : c
        ),
      });
    },

    deleteBeatFromPlan: (beatId) => {
      const s = get();
      if (s.dataSourceMode === "live") {
        if (liveBlocked(get, (g) => g.canApprovePlan, "修改细纲")) return;
        set({ livePlanDirty: s.activeCh });
      }
      set({
        chapters: s.chapters.map((c) =>
          c.ch === s.activeCh && c.plan && c.plan.beats.length > 1
            ? { ...c, plan: { ...c.plan, beats: c.plan.beats.filter((b) => b.id !== beatId) } }
            : c
        ),
      });
    },

    generateDraftByAI: () => {
      const s = get();
      if (s.dataSourceMode === "live") {
        // 只推进一步（DRAFT → CHECK）：写完停下，作者先看初稿、可以改，再点审校
        if (liveBlocked(get, (g) => g.canDraft, "起稿")) return;
        void liveCall(set, get, "AI 起稿", () => studioApi.runnerStep("one"), {
          ok: "Writer 正在后台按细纲起稿…",
        });
        return;
      }
      const ch = s.activeCh;
      const chMeta = s.chapters.find((c) => c.ch === ch);
      if (!chMeta) return;

      // Use real archived draft if available (e.g. Ch 6 v13 in 《逐霜》, or DATASET version if exists in 《逐霜》!)
      let paras: Paragraph[] = [];
      let scenes: SceneItem[] = chMeta.plan?.scenes || [];

      if (s.activeBookId === "zhushuang") {
        const origCh = DATASET.chapters.find((c) => c.ch === ch);
        const origVer =
          ch === 6
            ? DATASET.versions["13"]
            : origCh?.current
            ? DATASET.versions[String(origCh.current)]
            : null;
        if (origVer) {
          paras = deepClone(origVer.paragraphs);
          scenes = deepClone(origVer.scenes);
        }
      }

      if (paras.length === 0) {
        const plan =
          chMeta.plan ||
          synthesizePlanForChapter(ch, chMeta.outline_summary, s.entities, s.threads, ch - 1);
        paras = synthesizeDraftFromPlan(ch, chMeta.title, plan, s.entities, s.styleProfile);
        scenes = plan.scenes;
      }


      set({
        pipelineStage: "draft",
        machineState: "DRAFT",
        machineNote: `Writer 已装载 Context Pack 并按细纲完成第 ${ch} 章初稿（共 ${paras.length} 段）`,
        manuscriptMode: "prose",
        baseParagraphs: deepClone(paras),
        workingParagraphs: deepClone(paras),
        activeScenes: scenes,
        activeVersionLabel: `初稿 (共 ${paras.length} 段)`,
        spentChars: s.spentChars + 14_200,
        llmCalls: s.llmCalls + 2,
      });
      get().showToast(`AI Writer 已按本章细纲与文风档案生成第 ${ch} 章初稿！可自由润色或提交审校`);
    },

    startManualDraft: () => {
      const s = get();
      if (s.dataSourceMode === "live") {
        get().showToast("Live 模式暂不支持从空白手写起稿：后端的版本链从 Writer 初稿开始，可以先 AI 起稿再改");
        return;
      }
      const ch = s.activeCh;
      const chMeta = s.chapters.find((c) => c.ch === ch);
      const firstScene = chMeta?.plan?.scenes[0]?.id || "s1";
      const firstPid = `p${String(ch).padStart(3, "0")}-001`;
      const initParas: Paragraph[] = [
        {
          seq: 0,
          pid: firstPid,
          scene: firstScene,
          text: "",
        },
      ];
      set({
        pipelineStage: "draft",
        machineState: "DRAFT",
        manuscriptMode: "prose",
        baseParagraphs: initParas,
        workingParagraphs: initParas,
        activeScenes: chMeta?.plan?.scenes || [{ id: "s1", location: "", characters: [] }],
        activeVersionLabel: "作者手写初稿",
      });
    },

    addNewParagraph: () => {
      const s = get();
      const maxNum = s.workingParagraphs.reduce((acc, p) => {
        const m = p.pid.match(/-(\d+)$/);
        return m ? Math.max(acc, parseInt(m[1], 10)) : acc;
      }, 0);
      const nextPid = `p${String(s.activeCh).padStart(3, "0")}-${String(maxNum + 1).padStart(3, "0")}`;
      const lastScene =
        s.workingParagraphs[s.workingParagraphs.length - 1]?.scene ||
        s.activeScenes[0]?.id ||
        "s1";
      const nextList = [
        ...s.workingParagraphs,
        { seq: s.workingParagraphs.length, pid: nextPid, scene: lastScene, text: "" },
      ];
      set({ workingParagraphs: nextList });
      return nextPid;
    },

    aiPolishParagraph: (pid, styleMode) => {
      const s = get();
      if (s.dataSourceMode === "live") {
        get().showToast("Live 模式没有单段润色接口：可以直接改这段，或在 Router 里用「重写第 N 章……」");
        return;
      }
      const target = s.workingParagraphs.find((p) => p.pid === pid);
      if (!target || !target.text.trim()) return;
      const addition =
        styleMode === "expand"
          ? "风声掠过廊柱细缝，器物边缘泛起一层极薄的寒意，连呼吸声都压得极轻。"
          : "";
      const nextText =
        styleMode === "expand"
          ? `${target.text.trim()}${addition}`
          : target.text
              .replace(/不禁|顿时|刹那间/g, "")
              .trim();
      get().updateParagraphText(pid, nextText);
      set({ spentChars: s.spentChars + 1400, llmCalls: s.llmCalls + 1 });
      get().showToast(
        styleMode === "expand" ? `已按本书冷峻器物文风扩写段落 [${pid}]` : `已精简收敛段落 [${pid}] 句式`
      );
    },

    jumpToParagraphAndIssue: (pid, issueId) => {
      set((s) => ({
        highlightedPid: pid,
        focusedIssueId: issueId,
        centerView: "chapter",
        rightTab: issueId !== null ? "artifacts" : s.rightTab,
      }));
    },

    updateParagraphText: (pid, text) => {
      // Live 下也只改本地：「保存修改」时一次提交（见 saveLiveEdits）
      set((s) => ({
        workingParagraphs: s.workingParagraphs.map((p) => (p.pid === pid ? { ...p, text } : p)),
      }));
    },

    splitParagraphAfter: (pid, beforeText, afterText) => {
      const s = get();
      const idx = s.workingParagraphs.findIndex((p) => p.pid === pid);
      if (idx === -1) return pid;
      const maxNum = s.workingParagraphs.reduce((acc, p) => {
        const m = p.pid.match(/-(\d+)$/);
        return m ? Math.max(acc, parseInt(m[1], 10)) : acc;
      }, 0);
      const nextPid = `p${String(s.activeCh).padStart(3, "0")}-${String(maxNum + 1).padStart(3, "0")}`;
      const curPara = s.workingParagraphs[idx];
      const nextList = [...s.workingParagraphs];
      nextList[idx] = { ...curPara, text: beforeText };
      nextList.splice(idx + 1, 0, {
        seq: idx + 1,
        pid: nextPid,
        scene: curPara.scene,
        text: afterText,
      });
      set({
        workingParagraphs: nextList.map((p, i) => ({ ...p, seq: i })),
      });
      return nextPid;
    },

    pinEntity: (entityId) => {
      set((s) => ({
        pinnedEntityIds: s.pinnedEntityIds.includes(entityId)
          ? s.pinnedEntityIds
          : [entityId, ...s.pinnedEntityIds],
      }));
    },

    unpinEntity: (entityId) => {
      set((s) => ({
        pinnedEntityIds: s.pinnedEntityIds.filter((id) => id !== entityId),
      }));
    },

    resolveDiffHunk: (hunkId, decision) => {
      const s = get();
      const { nextBase, nextTarget } = resolveHunkInParagraphs(
        s.baseParagraphs,
        s.workingParagraphs,
        hunkId,
        decision
      );
      set({
        baseParagraphs: nextBase,
        workingParagraphs: nextTarget,
      });
      get().showToast(decision === "accept" ? "已接受该处分句修订并写回段落" : "已回退该处修订并恢复原句");
    },

    resolveAllDiffHunks: (decision) => {
      const s = get();
      const chosen = decision === "accept" ? deepClone(s.workingParagraphs) : deepClone(s.baseParagraphs);
      set({
        baseParagraphs: chosen,
        workingParagraphs: chosen,
        manuscriptMode: "prose",
      });
      get().showToast(
        decision === "accept" ? "已全部采纳本轮修订补丁，切换回沉浸正文" : "已全部还原为上一版初稿正文"
      );
    },

    setBeatAnnotation: (beatId, note) => {
      set((s) => ({
        beatAnnotations: { ...s.beatAnnotations, [beatId]: note },
      }));
    },

    reviseBeatSheet: (feedback) => {
      const s = get();
      if (s.dataSourceMode === "live") {
        // 退回重拟：本地改过的细纲先存成「被退回的那版」，再把意见和逐节拍批注一起交给 Architect
        const notes = Object.fromEntries(Object.entries(s.beatAnnotations).filter(([, v]) => v.trim()));
        if (!feedback.trim() && !Object.keys(notes).length) return;
        if (liveBlocked(get, (g) => g.canApprovePlan, "退回细纲")) return;
        const ch = s.activeCh;
        const plan = s.livePlanDirty === ch ? s.chapters.find((c) => c.ch === ch)?.plan : null;
        set({ livePlanDirty: null, beatAnnotations: {} });
        void liveCall(
          set,
          get,
          "按意见重拟细纲",
          async () => {
            if (plan) await studioApi.saveChapterPlan(ch, plan as unknown as Record<string, unknown>, false);
            return studioApi.regenerateChPlan(feedback.trim(), notes);
          },
          { ok: "已退回细纲，Architect 正在后台按你的意见重拟…" }
        );
        return;
      }
      if (!feedback.trim()) return;
      const chapters = s.chapters.map((c) => {
        if (c.ch !== s.activeCh || !c.plan) return c;
        const nextBeats = c.plan.beats.map((b, idx) =>
          idx === c.plan!.beats.length - 1
            ? { ...b, text: `${b.text}（按作者意见增补：${feedback.trim()}）` }
            : b
        );
        return {
          ...c,
          plan: { ...c.plan, beats: nextBeats },
        };
      });
      set({
        chapters,
        spentChars: s.spentChars + 4120,
        llmCalls: s.llmCalls + 1,
      });
      get().showToast("Architect 已结合你的批注重新生成本章滚动细纲");
    },

    approveBeatSheetAndDraft: () => {
      const s = get();
      const ch = s.activeCh;
      const chMeta = s.chapters.find((c) => c.ch === ch);
      if (s.dataSourceMode === "live") {
        // 批准后端 AWAIT_PLAN（作者改过就带上改过的细纲），只放行到 DRAFT，正文仍由「AI 起稿」触发
        if (liveBlocked(get, (g) => g.canApprovePlan, "批准细纲")) return;
        const plan = s.livePlanDirty === ch ? (chMeta?.plan as unknown as Record<string, unknown>) : undefined;
        set({ livePlanDirty: null });
        void liveCall(set, get, "批准细纲", () => studioApi.approveChPlan(plan, ["DRAFT"]), {
          ok: `第 ${ch} 章细纲已批准，可以起稿了`,
        });
        return;
      }

      set({
        chapters: s.chapters.map((c) => (c.ch === ch ? { ...c, plan_approved: true } : c)),
        pipelineStage: "draft",
        machineState: "DRAFT",
        machineNote:
          s.workingParagraphs.length > 0
            ? `第 ${ch} 章细纲已锁定，可继续编辑正文或点击右上角进入审校`
            : `第 ${ch} 章细纲已批准！请选择「AI Writer 一键起稿」或「亲自手写正文」`,
        manuscriptMode: "prose",
      });
      get().showToast(`第 ${ch} 章细纲已批准，进入第 2 步：写稿工作台`);
    },

    runCheckFromDraft: () => {
      const s = get();
      if (s.dataSourceMode === "live") {
        if (liveEditCount(s)) {
          get().showToast("正文还有没保存的修改：先「保存修改」，再审校（审校看的是后端保存的版本）");
          return;
        }
        if (liveBlocked(get, (g) => g.canCheck, "运行审校")) return;
        void liveCall(set, get, "运行审校", () => studioApi.runnerStep("until_gate"), {
          ok: "规则扫描、约束检测和 Editor 分诊正在后台进行…",
        });
        return;
      }
      if (s.activeBookId === "zhushuang" && s.activeCh === 6) {
        const fresh = buildCh6CuratedState();
        set({
          pipelineStage: "review",
          rightTab: "artifacts",
          machineState: "AWAIT_HUMAN",
          machineNote: "规则与约束扫描检出 3 处待拍板问题，已生成段落补丁预览（v13 → v14）",
          manuscriptMode: "diff",
          baseParagraphs: fresh.baseParagraphs,
          workingParagraphs: fresh.workingParagraphs,
          activeIssues: fresh.activeIssues,
          activeVersionLabel: "v14 (对比初稿 v13)",
          highlightedPid: "p006-003",
          focusedIssueId: 43,
          spentChars: s.spentChars + 18940,
          llmCalls: s.llmCalls + 3,
        });
      } else {
        // For newly written chapters: perform lightweight real lint + generate gentle polish diff on paragraph 1!
        const paras = deepClone(s.workingParagraphs).filter((p) => p.text.trim().length > 0);
        const polished = paras.map((p, idx) =>
          idx === 0 && !p.text.includes("——")
            ? { ...p, text: p.text.replace(/。/, "——四周气息微敛。") }
            : p
        );
        set({
          pipelineStage: "review",
          rightTab: "artifacts",
          machineState: "AWAIT_HUMAN",
          machineNote: "已完成规则扫描、时间线校验与细纲覆盖核查：未发现硬矛盾，附 1 处行文节奏润色建议",
          manuscriptMode: paras.length > 0 && polished[0]?.text !== paras[0]?.text ? "diff" : "prose",
          baseParagraphs: paras,
          workingParagraphs: polished,
          activeIssues: [],
          activeVersionLabel: "审校复核版",
          spentChars: s.spentChars + 9600,
          llmCalls: s.llmCalls + 2,
        });
      }
      get().showToast("已完成一致性规则扫描与 Editor 分诊，进入第 3 步：审校");
    },

    setIssueChoice: (issueId, choice) => {
      set((s) => ({
        issueChoices: { ...s.issueChoices, [issueId]: choice },
      }));
    },

    applyIssueRuling: (issueId, ruling, note = "") => {
      const s = get();
      const target = s.activeIssues.find((i) => i.id === issueId);
      if (!target) return;
      const labelMap: Record<RulingKind, string> = {
        resolved_implicitly: "已裁决为「前文隐式解决」并自动补写结束增量",
        intentional: "已裁决为「有意留白伏笔」并登记至伏笔线索表",
        detector_error: "已标记为「检测器误报」并加入本章抑制集",
        accept: "已单条放行该问题",
      };
      if (s.dataSourceMode === "live") {
        void liveCall(set, get, `裁决问题 #${issueId}`, () => studioApi.ruleIssue(issueId, ruling, note), {
          ok: labelMap[ruling],
        });
        return;
      }

      const nextDeltas = [...s.deltas];
      let nextThreads = [...s.threads];

      if (ruling === "resolved_implicitly") {
        for (const fid of target.fact_ids) {
          const f = s.facts.find((item) => item.id === fid);
          if (f) {
            nextDeltas.push({
              id: Date.now() + fid,
              ch: Math.max(0, target.ch - 1),
              version: null,
              entity: f.entity,
              slot: f.slot,
              key: f.key,
              op: "end",
              value: null,
              days: null,
              quote: note || `审校裁决 Issue #${issueId} 隐式已解决`,
              pid: null,
              source: "ruling",
              void: 0,
            });
          }
        }
      } else if (ruling === "intentional") {
        const tid = `th_ruling_${issueId}`;
        if (!nextThreads.some((t) => t.id === tid)) {
          nextThreads = [
            ...nextThreads,
            {
              id: tid,
              title: note || target.message.slice(0, 36),
              plant_ch: target.ch,
              payoff_ch: s.nChapters,
            },
          ];
        }
      }

      const nextFacts = replayFactsFromDeltas(s.entities, nextDeltas);
      const nextIssues = s.activeIssues.map((i) =>
        i.id === issueId
          ? {
              ...i,
              status: (ruling === "accept" ? "accepted" : "ruled") as ReviewIssue["status"],
              ruling,
            }
          : i
      );

      set({
        deltas: nextDeltas,
        facts: nextFacts,
        threads: nextThreads,
        activeIssues: nextIssues,
      });

      get().showToast(labelMap[ruling]);
    },

    reproposeIssuePlan: (issueId, feedback) => {
      if (!feedback.trim()) return;
      const s = get();
      if (s.dataSourceMode === "live") {
        void liveCall(set, get, `重拟问题 #${issueId} 的修改方案`, () => studioApi.reproposeIssue(issueId, feedback), {
          ok: `Editor 已按你的意见重拟问题 #${issueId} 的方案`,
        }).then((r) => {
          if (r) set((cur) => ({ issueChoices: { ...cur.issueChoices, [issueId]: "approve" } }));
        });
        return;
      }
      const nextIssues = s.activeIssues.map((iss) => {
        if (iss.id !== issueId) return iss;
        return {
          ...iss,
          edit_mode: "patch" as const,
          proposal: `【按作者意见重拟】${feedback.trim()}（锁定其余无关段落不动，仅精准调整 ${
            iss.pids.join(", ") || "目标句"
          } 的措辞与因果铺垫）`,
          alt: null,
        };
      });
      set({
        activeIssues: nextIssues,
        issueChoices: { ...s.issueChoices, [issueId]: "approve" },
        spentChars: s.spentChars + 3650,
        llmCalls: s.llmCalls + 1,
      });
      get().showToast(`Editor 已结合你的反馈重拟 Issue #${issueId} 执行方案`);
    },

    submitReviewAndAdvance: () => {
      const s = get();
      if (s.dataSourceMode === "live") {
        if (liveEditCount(s)) {
          get().showToast("正文还有没保存的修改：先「保存修改」（保存后会按新正文重新检测）");
          return;
        }
        if (liveBlocked(get, (g) => g.canReview, "提交审校结果")) return;
        // 采纳 = approve；选了 Editor 的备选方案 = 先把它设成这条问题的修改方案再采纳；放行 = ignore
        const open = s.activeIssues.filter((i) => i.status === "open" && i.action !== "drop" && i.action !== "none");
        const decisions: Record<number, "approve" | "ignore"> = {};
        const useAlt: Array<{ id: number; alt: string }> = [];
        for (const iss of open) {
          const choice = s.issueChoices[iss.id] || "approve";
          decisions[iss.id] = choice === "ignore" ? "ignore" : "approve";
          if (choice === "alt" && iss.alt) useAlt.push({ id: iss.id, alt: iss.alt });
        }
        void liveCall(
          set,
          get,
          "提交审校结果",
          async () => {
            for (const a of useAlt) await studioApi.instructIssue(a.id, a.alt);
            return studioApi.applyReview(decisions);
          },
          {
            ok: (r) =>
              r.decision === "revise"
                ? "已提交：Writer 正在后台按采纳的意见修订，修完会自动复检"
                : r.decision === "recheck"
                ? "已提交：设定已按拍板修改，正在后台复检"
                : "已提交：本章通过审校，正在后台定稿并抽取设定",
          }
        );
        return;
      }
      const nextDeltas = [...s.deltas];
      let nextParas = deepClone(s.workingParagraphs);

      for (const iss of s.activeIssues) {
        if (iss.status !== "open" || iss.action === "drop" || iss.action === "none") continue;
        const choice = s.issueChoices[iss.id] || "approve";
        if (choice === "ignore") continue;

        if (choice === "approve" && iss.canon_ops.length > 0) {
          for (const op of iss.canon_ops) {
            if (op.op === "set" && op.entity && op.slot && op.value) {
              nextDeltas.push({
                id: Date.now() + Math.floor(Math.random() * 1000),
                ch: op.ch ?? 0,
                version: null,
                entity: op.entity,
                slot: op.slot,
                key: op.key || "",
                op: "set",
                value: op.value,
                days: null,
                quote: `Issue #${iss.id} 审阅拍板补登`,
                pid: null,
                source: "ruling",
                void: 0,
              });
            }
          }
        }

        if (iss.id === 44 && choice === "alt") {
          nextParas = nextParas.map((p) =>
            p.pid === "p006-012"
              ? {
                  ...p,
                  text: p.text.replace("那老道", "宗主他老人家") + "老周说到半截自觉失言，手里抹布在灶沿上猛地一顿。",
                }
              : p
          );
        }
      }

      if (s.activeBookId === "zhushuang" && s.activeCh === 6 && DATASET.versions["16"]) {
        const v16Paras = deepClone(DATASET.versions["16"].paragraphs);
        if (s.issueChoices[44] !== "alt") {
          nextParas = v16Paras;
        }
      } else if (s.activeBookId === "zhushuang" && s.activeCh === 30 && DATASET.versions["108"]) {
        nextParas = deepClone(DATASET.versions["108"].paragraphs);
      }

      const chMeta = s.chapters.find((c) => c.ch === s.activeCh);
      const ensuredExtraction =
        s.activeExtraction ||
        buildLiveExtractionFromParagraphs(
          s.activeCh,
          chMeta?.title || `第${s.activeCh}章`,
          nextParas,
          s.entities,
          s.threads,
          chMeta?.plan?.story_day || s.activeCh
        );

      const nextFacts = replayFactsFromDeltas(s.entities, nextDeltas);
      const updatedIssues = s.activeIssues.map((iss) => {
        if (iss.status !== "open" || iss.action === "drop" || iss.action === "none") return iss;
        const choice = s.issueChoices[iss.id] || "approve";
        return {
          ...iss,
          status: (choice === "ignore" ? "accepted" : iss.canon_ops.length ? "ruled" : "fixed") as ReviewIssue["status"],
        };
      });

      if (s.gateMode === "auto") {
        set({
          deltas: nextDeltas,
          facts: nextFacts,
          baseParagraphs: nextParas,
          workingParagraphs: nextParas,
          activeIssues: updatedIssues,
          activeExtraction: ensuredExtraction,
          canonCheckedKeys: buildDefaultCanonChecks(ensuredExtraction),
          pipelineStage: "canon",
          manuscriptMode: "prose",
          spentChars: s.spentChars + 9420,
          llmCalls: s.llmCalls + 2,
        });
        get().commitCanonWriteback();
        return;
      }

      set({
        deltas: nextDeltas,
        facts: nextFacts,
        baseParagraphs: nextParas,
        workingParagraphs: nextParas,
        activeIssues: updatedIssues,
        activeExtraction: ensuredExtraction,
        canonCheckedKeys: buildDefaultCanonChecks(ensuredExtraction),
        pipelineStage: "canon",
        rightTab: "artifacts",
        machineState: "AWAIT_EXTRACT",
        machineNote: "审校通过！Continuity Manager 已完成增量抽取与引句校验，请核准回灌并开启下一章",
        manuscriptMode: "prose",
        activeVersionLabel: "终审通过 · 待回灌设定库",
        highlightedPid: null,
        focusedIssueId: null,
        spentChars: s.spentChars + 9420,
        llmCalls: s.llmCalls + 2,
      });
      get().showToast("审校通过！进入第 4 步：核准状态回灌后即可开启下一章");
    },

    toggleCanonCheck: (key) => {
      set((s) => ({
        canonCheckedKeys: { ...s.canonCheckedKeys, [key]: !s.canonCheckedKeys[key] },
      }));
    },

    setCanonRejectReason: (key, reason) => {
      set((s) => ({ canonRejectReasons: { ...s.canonRejectReasons, [key]: reason } }));
    },

    setAllCanonChecks: (checked) => {
      const s = get();
      const next: Record<string, boolean> = {};
      for (const k of Object.keys(s.canonCheckedKeys)) {
        next[k] = checked;
      }
      set({ canonCheckedKeys: next });
    },

    startNewBook: (form) => {
      if (get().dataSourceMode !== "live") return;
      void liveCall(set, get, "新开一部", () => studioApi.startBook(form), {
        ok: () => `已新开《${form.title}》，Architect 正在规划本部粗纲，到粗纲审批点会停下等你`,
        follow: true,
      });
    },

    resolveBookThread: (tid, how) => {
      if (get().dataSourceMode !== "live") return;
      const title = get().liveSnapshot?.threads.find((t) => t.id === tid)?.title || tid;
      void liveCall(
        set,
        get,
        how === "close" ? "收掉线索" : "升级跨部线索",
        () => (how === "close" ? studioApi.closeThread(tid, "作者在部末判定收掉") : studioApi.promoteThread(tid)),
        {
          ok: () =>
            how === "close" ? `线索「${title}」已收掉，不再催办` : `线索「${title}」已升级为跨部线索，留给后面的部收`,
          follow: false,
        }
      );
    },

    addBookCast: (bookId, entityIds) => {
      if (get().dataSourceMode !== "live" || !entityIds.length) return;
      void liveCall(set, get, "引入配角", () => studioApi.addCast(bookId, entityIds), {
        ok: () => `已把 ${entityIds.length} 个别部配角引入本部，后续章节可以看到他们（带着最近一次出场时的状态）`,
        follow: false,
      });
    },

    postReviewChapter: (ch) => {
      if (get().dataSourceMode !== "live") return;
      void liveCall(set, get, "标记补审", () => studioApi.postReview(ch), {
        ok: (r) =>
          `第 ${ch} 章已标记补审（${r.gates.map((g) => GATE_LABEL[g] || g).join("、")}）` +
          (r.accepted ? `；自动定稿时遗留的 ${r.accepted} 个问题记为已接受` : ""),
        follow: false,
      });
    },

    commitCanonWriteback: () => {
      const s = get();
      const ext = s.activeExtraction;
      const ch = s.activeCh;
      if (!ext) return;

      if (s.dataSourceMode === "live") {
        if (liveBlocked(get, (g) => g.canCommitCanon, "核准回灌")) return;
        // 取消勾选的增量按内容对上后端 AWAIT_CANON 的 delta id，连同理由一起提交（D35）
        const unchecked = ext.deltas
          .map((d, idx) => ({ d, key: `delta-${idx}` }))
          .filter(({ key }) => !s.canonCheckedKeys[key]);
        // 后端的回灌审批只管状态增量；伏笔、新实体、别名、备注的取消勾选目前提交不了，要说清楚
        const after = canonCommitHint(s);
        const otherUnchecked = Object.entries(s.canonCheckedKeys).filter(([k, v]) => !v && !k.startsWith("delta-")).length;
        void liveCall(
          set,
          get,
          "核准回灌",
          async () => {
            const g = await studioApi.getGates();
            if (g.gate !== "canon") throw new Error("后端已经不在回灌审批点（可能被自动值守放行了）");
            const pool = [...(g.pending?.deltas || [])];
            const rejections = unchecked.flatMap(({ d, key }) => {
              const i = pool.findIndex(
                (p) =>
                  p.entity === d.entity && p.slot === d.slot && (p.key || "") === (d.key || "") &&
                  p.op === d.op && (p.value ?? null) === (d.value ?? null)
              );
              if (i < 0) return [];
              const [hit] = pool.splice(i, 1);
              return [{ delta_id: hit.id, reason: s.canonRejectReasons[key] || ("extract_error" as const) }];
            });
            return studioApi.commitCanon(rejections);
          },
          {
            ok: (r) =>
              `第 ${ch} 章已核准回灌${r.rejected ? `（判 ${r.rejected} 条为抽取误报）` : ""}；${after}` +
              (otherUnchecked ? `；另有 ${otherUnchecked} 项伏笔 / 实体 / 备注的取消勾选后端暂不支持，已按保留处理` : ""),
          }
        );
        set({ canonRejectReasons: {} });
        return;
      }

      let nextEntities = deepClone(s.entities);
      const nextDeltas = deepClone(s.deltas);
      const nextThreadEvents = deepClone(s.threadEvents);
      const nextNotes = deepClone(s.notes);

      let addedDeltas = 0;
      let addedThreads = 0;
      let promotedEntities = 0;

      ext.new_entities.forEach((ne, idx) => {
        if (!s.canonCheckedKeys[`ent-${idx}`]) return;
        const existing = nextEntities.find((e) => e.id === ne.id);
        if (existing) {
          existing.status = "active";
        } else {
          nextEntities.push({
            id: ne.id,
            kind: ne.kind,
            name: ne.name,
            aliases: [],
            tier: "minor",
            first_ch: ch,
            status: "active",
          });
        }
        promotedEntities++;
      });

      ext.new_aliases.forEach((na, idx) => {
        if (!s.canonCheckedKeys[`alias-${idx}`]) return;
        nextEntities = nextEntities.map((e) =>
          e.id === na.entity && !e.aliases.includes(na.alias)
            ? { ...e, aliases: [...e.aliases, na.alias] }
            : e
        );
      });

      let maxDeltaId = nextDeltas.reduce((m, d) => Math.max(m, d.id), 500);
      const newVid = Object.keys(s.versionsMap).length + 200;
      ext.deltas.forEach((d, idx) => {
        if (!s.canonCheckedKeys[`delta-${idx}`]) return;
        nextDeltas.push({
          id: ++maxDeltaId,
          ch,
          version: newVid,
          entity: d.entity,
          slot: d.slot,
          key: d.key || "",
          op: d.op,
          value: d.value ?? null,
          days: d.days ?? null,
          quote: d.quote,
          pid: d.pid ?? null,
          source: "extract",
          void: 0,
        });
        addedDeltas++;
      });

      let maxEvId = nextThreadEvents.reduce((m, e) => Math.max(m, e.id), 300);
      ext.threads.forEach((t, idx) => {
        if (!s.canonCheckedKeys[`thread-${idx}`]) return;
        nextThreadEvents.push({
          id: ++maxEvId,
          thread: t.thread,
          ch,
          version: newVid,
          kind: t.kind,
          quote: t.quote,
        });
        addedThreads++;
      });

      let maxNoteId = nextNotes.reduce((m, n) => Math.max(m, n.id), 300);
      ext.notes.forEach((n, idx) => {
        if (!s.canonCheckedKeys[`note-${idx}`]) return;
        nextNotes.push({
          id: ++maxNoteId,
          ch,
          version: newVid,
          entity: n.entity,
          text: n.text,
          quote: n.quote,
        });
      });

      const nextFacts = replayFactsFromDeltas(nextEntities, nextDeltas);
      const nextCommitted = s.canonCommittedChs.includes(ch)
        ? s.canonCommittedChs
        : [...s.canonCommittedChs, ch].sort((a, b) => a - b);

      // Persist finalized version into versionsMap so re-clicking this chapter preserves the finalized prose!
      const nextVersionsMap = {
        ...s.versionsMap,
        [String(newVid)]: {
          meta: {
            id: newVid,
            ch,
            parent: null,
            actor: "author",
            reason: "finalize",
            created_at: Date.now() / 1000,
          },
          paragraphs: deepClone(s.workingParagraphs),
          scenes: deepClone(s.activeScenes),
          issues: [],
          extraction: deepClone(ext),
          context_pack: deepClone(s.activeContextPack),
        },
      };

      const nextChapters = s.chapters.map((c) =>
        c.ch === ch
          ? { ...c, current: newVid, final: true, story_day: ext.story_day, summary: ext.summary }
          : c
      );

      set({
        entities: nextEntities,
        deltas: nextDeltas,
        facts: nextFacts,
        threadEvents: nextThreadEvents,
        notes: nextNotes,
        canonCommittedChs: nextCommitted,
        canonRejectReasons: {},
        versionsMap: nextVersionsMap,
        baseParagraphs: deepClone(s.workingParagraphs),
        activeIssues: s.activeIssues.map((iss) =>
          iss.status === "open" ? { ...iss, status: "fixed" as const } : iss
        ),
        manuscriptMode: "prose",
        chapters: nextChapters,
        machineState: ch >= s.nChapters ? "DONE" : "FINALIZED",
        machineNote: `第 ${ch} 章已定稿回灌：新增 ${addedDeltas} 条时态事实、推进 ${addedThreads} 条伏笔${
          promotedEntities ? `、转正 ${promotedEntities} 个新实体` : ""
        }`,
        activeVersionLabel: `已定稿入库`,
        knowledgeSliderCh: Math.max(s.knowledgeSliderCh, ch),
      });

      // Refresh bookshelf writtenChs count
      const refreshedSnaps = {
        ...get().bookSnapshots,
        [get().activeBookId]: captureCurrentSnapshot(get()),
      };
      set({ bookSnapshots: refreshedSnaps, bookshelf: summarizeBookshelf(refreshedSnaps) });

      get().showToast(`第 ${ch} 章定稿回灌完成！点击主画布接力按钮即可直接开启第 ${ch + 1} 章`);
    },

    reviseGlobalPlan: (kind, feedback) => {
      if (!feedback.trim()) return;
      const s = get();
      if (s.dataSourceMode === "live") {
        // 设定集 / 粗纲只在各自的审批点改；开写以后改设定要走 Router（会做跨章影响分析）
        const waitState = { bible: "AWAIT_BIBLE", outline: "AWAIT_OUTLINE" } as const;
        const st = s.liveSnapshot?.machine.state;
        if (kind !== "style" && st !== waitState[kind]) {
          get().showToast(
            `${kind === "bible" ? "设定集" : "粗纲"}已经批准（状态机现在是 ${st}）：开写以后改设定请用 Router，会做跨章影响分析`
          );
          return;
        }
        const label = { bible: "设定集", outline: "粗纲", style: "文风档案" }[kind];
        void liveCall(set, get, `按意见修订${label}`, () => studioApi.revisePlan(kind, feedback), {
          ok: `Architect 已按意见修订${label}${kind === "style" ? "" : "，请重新审阅"}`,
        });
        return;
      }
      if (kind === "bible") {
        set({
          bible: {
            ...s.bible,
            premise: `${s.bible.premise} 【修订补充：${feedback.trim()}】`,
          },
          bibleApproved: false,
          spentChars: s.spentChars + 6200,
          llmCalls: s.llmCalls + 1,
        });
        get().showToast("Architect 已按意见更新世界圣经，请审阅批准");
      } else if (kind === "outline") {
        set({
          outlineApproved: false,
          spentChars: s.spentChars + 7800,
          llmCalls: s.llmCalls + 1,
        });
        get().showToast("Architect 已按意见微调粗纲节奏");
      } else {
        set({
          styleProfile: {
            ...s.styleProfile,
            narrativeVoice: `${s.styleProfile.narrativeVoice}（作者增补偏好：${feedback.trim()}）`,
          },
          spentChars: s.spentChars + 2900,
          llmCalls: s.llmCalls + 1,
        });
        get().showToast("已同步更新文风与角色口吻蒸馏档案");
      }
    },

    approveGlobalPlan: (kind) => {
      const s = get();
      if (s.dataSourceMode === "live") {
        const st = s.liveSnapshot?.machine.state;
        const want = kind === "bible" ? "AWAIT_BIBLE" : "AWAIT_OUTLINE";
        if (st !== want) {
          get().showToast(`状态机现在是 ${st}，不在等待批准${kind === "bible" ? "设定集" : "粗纲"}`);
          return;
        }
        void liveCall(
          set,
          get,
          `批准${kind === "bible" ? "设定集" : "粗纲"}`,
          async () => {
            await studioApi.approvePlan(kind);
            return studioApi.runnerStep("until_gate");
          },
          {
            ok: kind === "bible" ? "设定集已批准，Architect 正在后台写粗纲" : "粗纲已批准，Architect 正在后台写第 1 章细纲",
            follow: true,
          }
        );
        return;
      }
      if (kind === "bible") {
        set({
          bibleApproved: true,
          machineState: s.outlineApproved ? "AWAIT_CH_PLAN" : "AWAIT_OUTLINE",
          centerView: s.outlineApproved ? "chapter" : "outline",
        });
        get().showToast(
          s.outlineApproved
            ? "世界圣经已批准！进入第 1 章规划"
            : "世界圣经已批准！请继续确认全书粗纲后即可开写第 1 章"
        );
      } else {
        set({
          outlineApproved: true,
          workspaceMode: "writer",
          centerView: "chapter",
          pipelineStage: "plan",
          machineState: "AWAIT_CH_PLAN",
        });
        get().showToast("全书粗纲已批准锁定！正式进入第 1 章「1. 规划」工作台");
      }
    },

    setKnowledgeSliderCh: (ch) => set({ knowledgeSliderCh: ch }),
    setKnowledgeSelectedKind: (kind) => set({ knowledgeSelectedKind: kind }),
    setSelectedEntityId: (id) => set({ selectedEntityId: id }),

    sendCopilotCommand: async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed) return;
      const s = get();
      const now = new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });

      const userMsg: CopilotMessage = {
        id: `u-${Date.now()}`,
        role: "author",
        text: trimmed,
        timestamp: now,
      };
      set({ copilotMessages: [...s.copilotMessages, userMsg] });

      if (s.dataSourceMode === "live") {
        try {
          const res = await studioApi.sendCommand(trimmed);
          const replyMsg: CopilotMessage = {
            id: `r-${Date.now()}`,
            role: "router",
            text: res.text || res.question || res.preview || "指令已处理",
            timestamp: now,
            telemetry: {
              intent: res.type,
              slots: {},
              latencyMs: 320,
              charsIn: 680,
              charsOut: 140,
            },
            taskProposal:
              res.type === "proposal" && res.task_id
                ? {
                    id: res.task_id,
                    kind: "change_setting",
                    intent: "proposal",
                    slots: {},
                    preview: res.preview || "",
                    status: "proposed",
                    createdAt: now,
                  }
                : undefined,
          };
          set((cur) => ({ copilotMessages: [...cur.copilotMessages, replyMsg] }));
          if (res.type === "done") get().refreshLive();   // 暂停 / 继续 / 切模式这类控制指令改了后端状态
          return;
        } catch (err) {
          // Live 下不回退本地模拟的 Router：那会给出和后端书库对不上的「答案」
          set((cur) => ({
            copilotMessages: [
              ...cur.copilotMessages,
              { id: `r-${Date.now()}`, role: "router", text: `后端 Router 请求失败：${errText(err)}`, timestamp: now },
            ],
          }));
          return;
        }
      }

      const maxFinal = s.canonCommittedChs[s.canonCommittedChs.length - 1] || 5;
      const chMatch = trimmed.match(/第\s*(\d+)\s*章/);
      const targetCh = chMatch ? Math.min(s.nChapters, parseInt(chMatch[1], 10)) : maxFinal;

      if (/暂停|停下|停止生产/.test(trimmed)) {
        set((cur) => ({
          machineState: "PAUSED",
          copilotMessages: [
            ...cur.copilotMessages,
            {
              id: `r-${Date.now()}`,
              role: "router",
              text: "已将 `paused = true` 写入状态表，后台 Worker 完成当前原子步骤后将安全挂起。",
              timestamp: now,
              telemetry: {
                intent: "control",
                slots: { action: "pause" },
                latencyMs: 85,
                charsIn: 410,
                charsOut: 48,
              },
            },
          ],
        }));
        return;
      }
      if (/继续生产|恢复运行|继续写/.test(trimmed)) {
        set((cur) => ({
          machineState: "AWAIT_HUMAN",
          copilotMessages: [
            ...cur.copilotMessages,
            {
              id: `r-${Date.now()}`,
              role: "router",
              text: "已解除挂起标记（`paused = false`），Worker 已恢复监听状态机队列。",
              timestamp: now,
              telemetry: {
                intent: "control",
                slots: { action: "resume" },
                latencyMs: 78,
                charsIn: 405,
                charsOut: 46,
              },
            },
          ],
        }));
        return;
      }

      if (/改设定|改成|改为|替换设定|烙印.*右腕|左肩.*右肩/.test(trimmed)) {
        const taskId = Math.floor(100 + Math.random() * 900);
        const isLuoqiWrist = /洛七|烙印|腕/.test(trimmed);
        const preview = isLuoqiWrist
          ? `将作废：#58 第4章 洛七·伤势[left_wrist] = 左腕白鸦烙印\n将新增：第4章 洛七·伤势[right_wrist] = 右腕白鸦烙印（作者裁定）\n然后对第 4–${maxFinal} 章的所有定稿章节执行单向影响扫描（scan），列出需修改的正文段落供逐章拍板。`
          : `将按「${trimmed}」更新第 ${targetCh} 章设定增量（source=manual），重放全局 facts 表，并对第 ${targetCh} 章起的定稿章节执行跨章冲突扫描。`;

        set((cur) => ({
          copilotMessages: [
            ...cur.copilotMessages,
            {
              id: `r-${Date.now()}`,
              role: "router",
              text: "识别到「修改已定稿设定（change_setting）」意图。Router 不直接改库，请先确认以下变更预览：",
              timestamp: now,
              telemetry: {
                intent: "change_setting",
                slots: isLuoqiWrist
                  ? { entity: "c_luoqi", slot: "伤势", ch: 4, old_key: "left_wrist", key: "right_wrist" }
                  : { ch: targetCh, instruction: trimmed },
                latencyMs: 240,
                charsIn: 690,
                charsOut: 112,
              },
              taskProposal: {
                id: taskId,
                kind: "change_setting",
                intent: "change_setting",
                slots: { isLuoqiWrist, targetCh, utterance: trimmed },
                preview,
                status: "proposed",
                createdAt: now,
              },
            },
          ],
        }));
        return;
      }

      if (/粗纲|大纲|后续走向|提前登场/.test(trimmed)) {
        const fromCh = Math.max(maxFinal + 1, chMatch ? parseInt(chMatch[1], 10) : maxFinal + 1);
        const taskId = Math.floor(100 + Math.random() * 900);
        set((cur) => ({
          copilotMessages: [
            ...cur.copilotMessages,
            {
              id: `r-${Date.now()}`,
              role: "router",
              text: `识别到「调整后续粗纲（adjust_outline）」意图（前 ${maxFinal} 章已定稿锁定，仅重排第 ${fromCh}–${s.nChapters} 章）：`,
              timestamp: now,
              telemetry: {
                intent: "adjust_outline",
                slots: { from_ch: fromCh, instruction: trimmed },
                latencyMs: 210,
                charsIn: 660,
                charsOut: 95,
              },
              taskProposal: {
                id: taskId,
                kind: "adjust_outline",
                intent: "adjust_outline",
                slots: { from_ch: fromCh, instruction: trimmed },
                preview: `将由 Story Architect 结合第 ${maxFinal} 章末生效状态，按「${trimmed}」重写第 ${fromCh}–${s.nChapters} 章粗纲。`,
                status: "proposed",
                createdAt: now,
              },
            },
          ],
        }));
        return;
      }

      if (/文风|腔调|口吻|笔触|模仿|切换.*风格|换成.*风格/.test(trimmed)) {
        const taskId = Math.floor(100 + Math.random() * 900);
        const matchedAsset = s.styleAssets.find((a) => {
          const core = a.name.split("·")[0].trim();
          return (core.length >= 2 && trimmed.includes(core)) || trimmed.includes(a.name);
        });
        const fromCh = maxFinal + 1;
        const preview = matchedAsset
          ? `将挂载全局文风卡「${matchedAsset.name}」（融合保留当前人称与既有角色口吻），自第 ${fromCh} 章及后续规划/写稿起生效。`
          : `将按「${trimmed}」修订本书双层文风与角色口吻档案，自第 ${fromCh} 章及后续写稿起生效。`;

        set((cur) => ({
          copilotMessages: [
            ...cur.copilotMessages,
            {
              id: `r-${Date.now()}`,
              role: "router",
              text: `识别到「调整/切换后续文风（adjust_style）」意图，已生成待确认任务 #${taskId}：`,
              timestamp: now,
              telemetry: {
                intent: "adjust_style",
                slots: matchedAsset
                  ? { asset_id: matchedAsset.id, asset_name: matchedAsset.name, blend: true }
                  : { instruction: trimmed },
                latencyMs: 180,
                charsIn: 610,
                charsOut: 82,
              },
              taskProposal: {
                id: taskId,
                kind: "adjust_style",
                intent: "adjust_style",
                slots: {
                  assetId: matchedAsset?.id || null,
                  instruction: trimmed,
                },
                preview,
                status: "proposed",
                createdAt: now,
              },
            },
          ],
        }));
        return;
      }

      if (/重写|改写第/.test(trimmed)) {
        const rwCh = chMatch ? parseInt(chMatch[1], 10) : Math.max(1, maxFinal);
        const taskId = Math.floor(100 + Math.random() * 900);
        set((cur) => ({
          copilotMessages: [
            ...cur.copilotMessages,
            {
              id: `r-${Date.now()}`,
              role: "router",
              text: `识别到「定向重写章节（rewrite）」意图，已生成待确认任务 #${taskId}：`,
              timestamp: now,
              telemetry: {
                intent: "rewrite",
                slots: { ch: rwCh, instruction: trimmed },
                latencyMs: 195,
                charsIn: 640,
                charsOut: 88,
              },
              taskProposal: {
                id: taskId,
                kind: "rewrite",
                intent: "rewrite",
                slots: { ch: rwCh, instruction: trimmed },
                preview: `将按「${trimmed}」由 Writer 对第 ${rwCh} 章执行段落级 Patch 生成新版本，重抽增量并扫描第 ${rwCh + 1} 章起的连锁影响。`,
                status: "proposed",
                createdAt: now,
              },
            },
          ],
        }));
        return;
      }

      const matchedEntity = s.entities.find(
        (e) =>
          trimmed.includes(e.name) ||
          trimmed.includes(e.id) ||
          e.aliases.some((al) => al && trimmed.includes(al))
      );

      if (matchedEntity) {
        const computedFacts = getStateAfter(s.facts, targetCh, matchedEntity.id);
        const slotFilter = (["境界", "位置", "生死", "目标", "伤势", "持有物", "关系", "已知信息"] as const).find(
          (sl) => trimmed.includes(sl)
        );
        const filtered = slotFilter ? computedFacts.filter((f) => f.slot === slotFilter) : computedFacts;

        set((cur) => ({
          copilotMessages: [
            ...cur.copilotMessages,
            {
              id: `r-${Date.now()}`,
              role: "router",
              text:
                filtered.length > 0
                  ? `由 SQL 时态表精确检出：截至第 ${targetCh} 章末，【${matchedEntity.name}】（\`${matchedEntity.id}\`）共有 ${filtered.length} 条生效事实：`
                  : `截至第 ${targetCh} 章末，Canon 表中暂无【${matchedEntity.name}】${
                      slotFilter ? `在「${slotFilter}」槽位` : ""
                    }的生效记录。`,
              timestamp: now,
              telemetry: {
                intent: "query",
                slots: {
                  entity: matchedEntity.id,
                  ch: targetCh,
                  ...(slotFilter ? { slot: slotFilter } : {}),
                },
                latencyMs: 118,
                charsIn: 540,
                charsOut: 64,
              },
              factsCard: filtered.slice(0, 8),
            },
          ],
        }));
        return;
      }

      set((cur) => ({
        copilotMessages: [
          ...cur.copilotMessages,
          {
            id: `r-${Date.now()}`,
            role: "router",
            text: `没太看准具体实体或槽位——你可以输入当前书中的角色名（如${s.entities
              .slice(0, 3)
              .map((e) => e.name)
              .join("、")}）查设定，或发送改设定、重写某章、调整后续粗纲指令。`,
            timestamp: now,
            telemetry: {
              intent: "clarify",
              slots: {},
              latencyMs: 95,
              charsIn: 510,
              charsOut: 52,
            },
          },
        ],
      }));
    },

    confirmRouterTask: (msgId, taskId) => {
      const s = get();
      if (s.dataSourceMode === "live") {
        const markTask = (status: "confirmed" | "done") =>
          set((cur) => ({
            copilotMessages: cur.copilotMessages.map((m) =>
              m.id === msgId && m.taskProposal ? { ...m, taskProposal: { ...m.taskProposal, status } } : m
            ),
          }));
        const say = (text: string, extra: Partial<CopilotMessage> = {}) =>
          set((cur) => ({
            copilotMessages: [
              ...cur.copilotMessages,
              {
                id: `r-${Date.now()}`,
                role: "router",
                text,
                timestamp: new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" }),
                ...extra,
              },
            ],
          }));
        void (async () => {
          try {
            await studioApi.confirmTask(taskId);
          } catch (e) {
            get().showToast(`确认任务 #${taskId} 失败：${errText(e)}`);
            return;
          }
          markTask("confirmed");
          get().showToast(`任务 #${taskId} 已入队，后台执行中…`);
          const t = await waitTask(get, taskId);
          if (!t) return;
          get().refreshLive();
          if (t.status === "failed") {
            say(`任务 #${taskId} 执行失败：${String(t.result)}`);
            return;
          }
          markTask("done");
          // 改设定 → {from_ch, chapters}；重写某章 → {version, impact}：都带着后续定稿章节的影响扫描结果
          const res = (t.result || {}) as { from_ch?: number; chapters?: ImpactRow[]; impact?: ImpactRow[]; version?: number };
          const rows = res.chapters || res.impact;
          if (!rows) {
            say(`任务 #${taskId} 已执行完毕。`);
            return;
          }
          const fromCh = res.from_ch ?? (rows[0]?.ch || 0);
          if (!rows.length) {
            say(`任务 #${taskId} 已执行完毕${res.version ? `（新版本 v${res.version}）` : ""}，后续定稿章节没有检出冲突。`);
            return;
          }
          say(
            `任务 #${taskId} 已执行完毕${res.version ? `（新版本 v${res.version}）` : ""}。后续定稿章节里有 ${rows.length} 章和新设定冲突，请逐章选择处理方式：`,
            {
              impactReport: {
                fromCh,
                summary: "按故事顺序单向扫描后续定稿章节的结果：",
                chapters: impactChapters(rows, get().chapters),
              },
            }
          );
        })();
        return;
      }

      let foundKind: string | undefined;
      let foundSlots: Record<string, unknown> = {};
      const updated = s.copilotMessages.map((m) => {
        if (m.id !== msgId || !m.taskProposal) return m;
        foundKind = m.taskProposal.kind;
        foundSlots = m.taskProposal.slots || {};
        return {
          ...m,
          taskProposal: { ...m.taskProposal, status: "confirmed" as const },
        };
      });

      if (foundKind === "adjust_style") {
        const aid = foundSlots.assetId as string | null;
        const inst = (foundSlots.instruction as string) || "";
        const hitAsset = aid ? s.styleAssets.find((a) => a.id === aid) : undefined;
        const nextStyle = hitAsset
          ? assetToStyleProfile(hitAsset, s.entities, s.styleProfile, true)
          : {
              ...s.styleProfile,
              narrativeVoice: `${s.styleProfile.narrativeVoice} 【按指令调整：${inst}】`,
            };
        set({
          styleProfile: nextStyle,
          copilotMessages: updated.map((m) =>
            m.id === msgId && m.taskProposal
              ? { ...m, taskProposal: { ...m.taskProposal, status: "done" } }
              : m
          ),
        });
        get().showToast(
          hitAsset
            ? `已融合挂载文风卡「${hitAsset.name}」，后续章节立即生效`
            : "已按指令更新本书文风与角色口吻档案"
        );
        return;
      }

      if (foundKind === "change_setting") {
        const impactFollowup: CopilotMessage = {
          id: `r-impact-${Date.now()}`,
          role: "router",
          text: `任务 #${taskId} 已落盘并重放 \`facts\` 表。单向扫描（\`impact.scan\`）在后续章节检出 2 处正文段落与新设定不一致，请逐章选择处理方式：`,
          timestamp: new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" }),
          telemetry: {
            intent: "impact_scan",
            slots: { task_id: taskId, affected_chapters: [4, 6] },
            latencyMs: 520,
            charsIn: 4310,
            charsOut: 310,
          },
          impactReport: {
            fromCh: 4,
            summary: "设定变更后跨章一致性复检报告（按章节顺序单向收敛）：",
            chapters: [
              {
                ch: 4,
                title: "药棚里的烙印",
                version: 8,
                pid: "p004-009",
                quote: "宽袖滑下半寸，左腕内侧一道寸许长的白鸦烙印赫然渗出血珠。",
                message: "冲突：新设定已改为「右腕白鸦烙印」，此处仍写「左腕内侧」。",
                proposedPatch: "宽袖滑下半寸，右腕内侧一道寸许长的白鸦烙印赫然渗出血珠。",
                decision: "auto",
              },
              {
                ch: 6,
                title: "坐化的消息",
                version: 14,
                pid: "p006-015",
                quote: "白鸦烙印隔着袖子发烫，一按一跳一跳地疼，她把左袖口挽紧。",
                message: "冲突：新设定已改为「右腕白鸦烙印」，此处仍写「左袖口」。",
                proposedPatch: "白鸦烙印隔着袖子发烫，一按一跳一跳地疼，她把右袖口挽紧。",
                decision: "auto",
              },
            ],
          },
        };
        set({ copilotMessages: [...updated, impactFollowup] });
        get().showToast(`已确认任务 #${taskId}，已生成跨章连锁影响分析报告`);
      } else {
        set({
          copilotMessages: updated.map((m) =>
            m.id === msgId && m.taskProposal
              ? { ...m, taskProposal: { ...m.taskProposal, status: "done" } }
              : m
          ),
        });
        get().showToast(`任务 #${taskId} 已入队并由后台 Worker 执行完毕`);
      }
    },

    cancelRouterTask: (msgId, taskId) => {
      if (get().dataSourceMode === "live") {
        studioApi
          .cancelTask(taskId)
          .then(() => {
            set((s) => ({
              copilotMessages: s.copilotMessages.map((m) =>
                m.id === msgId && m.taskProposal ? { ...m, taskProposal: { ...m.taskProposal, status: "cancelled" } } : m
              ),
            }));
            get().showToast(`已取消任务 #${taskId}`);
          })
          .catch((e) => get().showToast(`取消任务 #${taskId} 失败：${errText(e)}`));
        return;
      }
      set((s) => ({
        copilotMessages: s.copilotMessages.map((m) =>
          m.id === msgId && m.taskProposal
            ? { ...m, taskProposal: { ...m.taskProposal, status: "cancelled" } }
            : m
        ),
      }));
      get().showToast(`已取消任务预览 #${taskId}`);
    },

    setImpactChapterDecision: (msgId, ch, decision) => {
      set((s) => ({
        copilotMessages: s.copilotMessages.map((m) => {
          if (m.id !== msgId || !m.impactReport) return m;
          return {
            ...m,
            impactReport: {
              ...m.impactReport,
              chapters: m.impactReport.chapters.map((c) => (c.ch === ch ? { ...c, decision } : c)),
            },
          };
        }),
      }));
    },

    executeImpactSweep: (msgId) => {
      const s = get();
      if (s.dataSourceMode === "live") {
        const report = s.copilotMessages.find((m) => m.id === msgId)?.impactReport;
        if (!report || report.swept) return;
        const decisions = Object.fromEntries(report.chapters.map((c) => [c.ch, c.decision]));
        const setReport = (fn: (r: NonNullable<CopilotMessage["impactReport"]>) => CopilotMessage["impactReport"]) =>
          set((cur) => ({
            copilotMessages: cur.copilotMessages.map((m) => (m.id === msgId && m.impactReport ? { ...m, impactReport: fn(m.impactReport) } : m)),
          }));
        void (async () => {
          let taskId: number;
          try {
            taskId = (await studioApi.impactSweep(report.fromCh, decisions)).task_id;
          } catch (e) {
            get().showToast(`执行 Sweep 失败：${errText(e)}`);
            return;
          }
          setReport((r) => ({ ...r, swept: true }));
          get().showToast(`Sweep 任务 #${taskId} 已入队：按故事顺序逐章复检并修复…`);
          const t = await waitTask(get, taskId);
          if (!t) return;
          get().refreshLive();
          if (t.status === "failed") {
            setReport((r) => ({ ...r, swept: false }));
            get().showToast(`Sweep 任务 #${taskId} 执行失败：${String(t.result)}`);
            return;
          }
          const results = (t.result || []) as Array<{ ch: number; status: string; version?: number }>;
          const byCh = new Map(results.map((r) => [r.ch, r]));
          setReport((r) => ({
            ...r,
            chapters: r.chapters.map((c) => {
              const hit = byCh.get(c.ch);
              return hit?.status === "patched"
                ? { ...c, repaired: true, proposedPatch: `已由 Writer 修复，生成新定稿 v${hit.version}` }
                : hit?.status === "clean"
                ? { ...c, proposedPatch: "前面的章节修好之后复检，这一章已经没有冲突" }
                : c;
            }),
          }));
          const patched = results.filter((r) => r.status === "patched").length;
          get().showToast(`Sweep 完成：自动修复 ${patched} 章，其余按你的选择保留或留给手改`);
        })();
        return;
      }
      let patchedCh6 = false;
      const nextMsgs = s.copilotMessages.map((m) => {
        if (m.id !== msgId || !m.impactReport) return m;
        const nextChs: ImpactAffectedChapter[] = m.impactReport.chapters.map((c) => {
          if (c.ch === 6 && c.decision === "auto") patchedCh6 = true;
          return { ...c, repaired: c.decision === "auto" };
        });
        return {
          ...m,
          impactReport: { ...m.impactReport, swept: true, chapters: nextChs },
        };
      });

      let nextParas = s.workingParagraphs;
      if (patchedCh6 && s.activeCh === 6) {
        nextParas = s.workingParagraphs.map((p) =>
          p.pid === "p006-015" ? { ...p, text: p.text.replace(/左腕/g, "右腕").replace(/左袖/g, "右袖") } : p
        );
      }

      set({
        copilotMessages: nextMsgs,
        workingParagraphs: nextParas,
        spentChars: s.spentChars + 8240,
        llmCalls: s.llmCalls + 2,
      });
      get().showToast("已完成单向连锁扫描修复（Sweep）：受影响章节段落已生成新版本并重放 Canon");
    },

    refreshStyleAssets: async () => {
      if (get().dataSourceMode !== "live") return;
      try {
        const res = await studioApi.listStyles();
        set({
          styleAssets: res.assets,
          embedConfigured: res.embed_configured,
        });
      } catch {
        // Keep cached assets if backend unreachable
      }
    },

    mountStyleToCurrentBook: async (assetId, blend = false) => {
      const s = get();
      const asset = s.styleAssets.find((a) => a.id === assetId);
      if (s.dataSourceMode === "live") {
        const res = await studioApi.mountStyleAsset(assetId, blend);
        set({
          styleProfile: styleFromBackend(res.style as Record<string, unknown>, s.entities, asset?.name || "已挂载文风"),
        });
        get().showToast(
          blend
            ? `已「保设定换文笔」融合挂载：${asset?.name || assetId}`
            : `已为《${s.bookTitle}》挂载文风卡：${asset?.name || assetId}`
        );
        return;
      }
      if (!asset) return;
      const next = assetToStyleProfile(asset, s.entities, s.styleProfile, blend);
      set({ styleProfile: next });
      get().showToast(
        blend
          ? `已融合「原稿底色 × ${asset.name}」，后续章节立即生效`
          : `已挂载全局文风卡「${asset.name}」并自动派生角色口吻卡`
      );
    },

    exportCurrentBookStyleToLibrary: async (name = "") => {
      const s = get();
      if (s.dataSourceMode === "live") {
        const res = await studioApi.exportCurrentStyle(name);
        await get().refreshStyleAssets();
        get().showToast(`已脱敏沉淀至全局文风库：${res.asset.name}`);
        return res.asset;
      }
      const newId = `manuscript_${Date.now().toString(36)}`;
      const cardName = name.trim() || `个人文风 · 《${s.bookTitle}》`;
      const created: StyleAssetItem = {
        id: newId,
        name: cardName,
        source_kind: "manuscript",
        source_ref: `提取自工程《${s.bookTitle}》`,
        tags: [s.styleProfile.pov.includes("第一人称") ? "第一人称" : "第三人称", "个人原稿沉淀"],
        chunk_count: 0,
        rag_enabled: false,
        card: {
          metrics: {
            pov: s.styleProfile.pov.includes("第一人称") ? "first" : "third",
            quote_style: s.styleProfile.quoteStyle.includes("「") ? "「」" : "“”",
            avg_para_chars: s.styleProfile.avgParaChars,
            short_para_ratio: s.styleProfile.shortParaRatio,
            dialogue_ratio: s.styleProfile.dialogueRatio,
          },
          narrative_voice: s.styleProfile.narrativeVoice,
          pacing_habit: s.styleProfile.pacingHabit,
          structural_craft: s.styleProfile.structuralCraft || "延续原稿开场切入与章末悬念留白习惯。",
          dialogue_archetypes:
            s.styleProfile.dialogueArchetypes ||
            s.styleProfile.characterVoices.map((v) => v.voice).join("；"),
          banned_words: s.styleProfile.bannedWords,
          exemplars: s.styleProfile.exemplars.map((e) => ({
            kind: e.kind,
            ch: 0,
            text: e.text,
          })),
        },
      };
      set({ styleAssets: [created, ...s.styleAssets] });
      get().showToast(`已脱敏沉淀至全局文风资产库：${cardName}`);
      return created;
    },

    deleteStyleAssetFromLibrary: async (assetId) => {
      const s = get();
      const target = s.styleAssets.find((a) => a.id === assetId);
      if (target?.source_kind === "preset") {
        get().showToast("内置精选名家预设卡受保护不可删除");
        return;
      }
      if (s.dataSourceMode === "live") {
        await studioApi.deleteStyleAsset(assetId);
        await get().refreshStyleAssets();
      } else {
        set({ styleAssets: s.styleAssets.filter((a) => a.id !== assetId) });
      }
      get().showToast(`已移除文风卡：${target?.name || assetId}`);
    },

    distillAuthorToLibrary: async ({ author, work, extraHint, cardName }) => {
      const s = get();
      if (s.dataSourceMode === "live") {
        const res = await studioApi.distillAuthorStyle({
          author,
          work,
          extra_hint: extraHint,
          card_name: cardName,
        });
        await get().refreshStyleAssets();
        get().showToast(`名家文风蒸馏完成：${res.asset.name}`);
        return res.asset;
      }
      // 离线演示模式同样演示熟知度自检（输入明显未知测试词时触发引导）
      const cleanAuthor = author.trim();
      const wellKnown = /江南|当年明月|鲁迅|东野圭吾|古龙|金庸|猫腻|乌贼|爱潜水的乌贼|余华|老舍|张爱玲|刘慈欣|马伯庸/;
      if (!wellKnown.test(cleanAuthor)) {
        throw new ApiError(
          `预训练语料对「${cleanAuthor}${work ? `·${work}` : ""}」的具体行文细节熟知度不足。为避免臆造，请切换至「本地语料 RAG 蒸馏」上传样章，或用「联网蒸馏」提取公开试读。`,
          422,
          "UNFAMILIAR_AUTHOR",
          ["local_rag", "web"]
        );
      }
      const created: StyleAssetItem = {
        id: `author_${Date.now().toString(36)}`,
        name: cardName?.trim() || (work?.trim() ? `${cleanAuthor} · 《${work.trim().replace(/^《|》$/g, "")}》风` : `${cleanAuthor} · 蒸馏文风卡`),
        source_kind: "author",
        source_ref: work?.trim() ? `${cleanAuthor}（${work.trim()}）` : cleanAuthor,
        tags: ["第三人称", "名家骨相蒸馏", "去玩梗约束"],
        chunk_count: 0,
        rag_enabled: false,
        card: {
          metrics: {
            pov: "third",
            quote_style: "“”",
            avg_para_chars: 68,
            short_para_ratio: 0.36,
            dialogue_ratio: 0.34,
            avg_sent_chars: 19.5,
          },
          narrative_voice: `提炼自${cleanAuthor}${work ? `《${work}》时期` : ""}的标志性笔触：注重具体器物与冷暖细节对照，克制抒情，严禁表面口头禅玩梗。${extraHint ? `（偏好：${extraHint}）` : ""}`,
          pacing_habit: "长短句错落有致，蓄势段沉稳绵密，转折处用极简短句收束。",
          structural_craft: "从局部生活切片或反常小细节切入，冲突层层递进，章末保留余味或认知悬念。",
          dialogue_archetypes: "台词精炼含蓄、潜台词丰富，贴合人物身份阅历。",
          banned_words: ["恐怖如斯", "倒吸一口凉气", "邪魅一笑"],
          exemplars: [
            {
              kind: "atmosphere",
              ch: 0,
              text: "暮色顺着青石街的屋檐一点点漫上来，铺子里的灯火次第亮了，却照不透巷口那团越聚越浓的寒雾。那人按了按袖底微凉的铁器，没有做声。",
            },
          ],
        },
      };
      set({ styleAssets: [created, ...s.styleAssets] });
      get().showToast(`已蒸馏并入库：${created.name}`);
      return created;
    },

    distillLocalToLibrary: async ({ files = [], sourcePath = "", rawText = "", title = "", extraHint = "", maxChunks = 100 }) => {
      const s = get();
      if (s.dataSourceMode === "live") {
        const res = await studioApi.distillLocalStyle({
          files,
          source_path: sourcePath,
          raw_text: rawText,
          title,
          extra_hint: extraHint,
          max_chunks: maxChunks,
        });
        await get().refreshStyleAssets();
        get().showToast(`本地语料动态 RAG 蒸馏完成：${res.asset.name}（已索引 ${res.asset.chunk_count} 段脱敏向量）`);
        return res.asset;
      }
      const textFiles = files.filter((f) => f.encoding !== "base64");
      const parsed =
        textFiles.length > 0
          ? parseMultipleChapterFiles(textFiles)
          : rawText.trim()
          ? parseManuscriptText(rawText, title || "本地样章")
          : { bookTitle: title || "本地 EPUB/长篇语料", chapters: [], totalChars: 0 };
      const metrics = parsed.chapters.length > 0
        ? analyzeStyleMetrics(parsed.chapters)
        : { pov: "third", quote_style: "“”", avg_para_chars: 64, short_para_ratio: 0.38, dialogue_ratio: 0.36, para_count: 80 };
      const exs = parsed.chapters.length > 0 ? pickStyleExemplars(parsed.chapters) : [];
      const chunkCount = Math.min(maxChunks, Math.max(18, parsed.chapters.length * 8 || 64));
      const assetName = title.trim() || parsed.bookTitle || (files[0]?.name.replace(/\.(txt|md|epub)$/i, "") ?? "本地网文蒸馏风");
      const created: StyleAssetItem = {
        id: `local_rag_${Date.now().toString(36)}`,
        name: assetName,
        source_kind: "local_rag",
        source_ref: files[0]?.name || sourcePath || `粘贴样章（${metrics.para_count}段）`,
        tags: [
          metrics.pov === "first" ? "第一人称" : "第三人称",
          "动态向量 RAG",
          "专名已脱敏",
        ],
        chunk_count: chunkCount,
        rag_enabled: true,
        card: {
          metrics: {
            pov: metrics.pov,
            quote_style: metrics.quote_style,
            avg_para_chars: metrics.avg_para_chars,
            short_para_ratio: metrics.short_para_ratio,
            dialogue_ratio: metrics.dialogue_ratio,
          },
          narrative_voice: `基于全书客观指标与分层抽样片段提炼：贴合原书用词节奏与感官密度，专有名词已脱敏处理。${extraHint ? `（${extraHint}）` : ""}`,
          pacing_habit: `均段长 ${metrics.avg_para_chars} 字，短段率 ${Math.round(metrics.short_para_ratio * 100)}%，对话占比 ${Math.round(metrics.dialogue_ratio * 100)}%。`,
          structural_craft: "写每章时按 ch_plan 场面自动从脱敏向量库动态召回 Top-3 匹配场景锚点，复刻原书节奏与钩子。",
          dialogue_archetypes: "贴合原书台词长短与交互呼吸感，挂载新书后自动适配各主角人设。",
          banned_words: ["恐怖如斯", "嘴角勾起一抹邪笑"],
          exemplars:
            exs.length > 0
              ? exs.slice(0, 3).map((e) => ({ kind: e.kind, ch: e.ch, text: e.text }))
              : [
                  {
                    kind: "dialogue",
                    ch: 1,
                    text: "“消息核实过了？”某甲按住桌沿，声音压得很低。\n“三处暗桩同时断了联系。”某乙推过半截火漆印，“来人比我们快了一步。”",
                  },
                ],
        },
      };
      set({ styleAssets: [created, ...s.styleAssets] });
      get().showToast(`已建立动态风格 RAG 卡片「${created.name}」（含 ${chunkCount} 段向量锚点）`);
      return created;
    },

    distillWebToLibrary: async ({ query = "", urls = "", extraHint = "", cardName = "" }) => {
      const s = get();
      const urlList = urls
        .split(/[\r\n,，]+/)
        .map((u) => u.trim())
        .filter(Boolean);
      if (s.dataSourceMode === "live") {
        const res = await studioApi.distillWebStyle({
          query,
          urls: urlList,
          extra_hint: extraHint,
          card_name: cardName,
        });
        await get().refreshStyleAssets();
        get().showToast(`联网文风蒸馏完成：${res.asset.name}`);
        return res.asset;
      }
      if (urlList.some((u) => /vip|paywall|chapter\/vip/i.test(u)) && !query.trim()) {
        throw new ApiError(
          "检测到目标链接包含 VIP 付费墙或登录限制，无法抓取正文。请复制几章免费试读文本切换至「本地语料/粘贴蒸馏」通道。",
          422,
          "WEB_INSUFFICIENT",
          ["local_rag"],
          urlList
        );
      }
      const label = cardName.trim() || `${query.trim() || "公开网页样章"} · 联网蒸馏风`;
      const created: StyleAssetItem = {
        id: `web_${Date.now().toString(36)}`,
        name: label,
        source_kind: "web",
        source_ref: [query.trim(), ...urlList.slice(0, 2)].filter(Boolean).join(" | "),
        tags: ["联网书评+试读聚合", "专名已脱敏"],
        chunk_count: urlList.length > 0 ? 24 : 0,
        rag_enabled: urlList.length > 0,
        card: {
          metrics: {
            pov: "third",
            quote_style: "“”",
            avg_para_chars: 62,
            short_para_ratio: 0.4,
            dialogue_ratio: 0.36,
          },
          narrative_voice: `综合公开试读摘录与深度书评拆解：叙事干脆利落、画面感鲜明，避免模板套话。${extraHint ? `（${extraHint}）` : ""}`,
          pacing_habit: "短段推进与高密度冲突对话结合，转场迅捷。",
          structural_craft: "开篇直入核心悬念，章末必留一处认知反差钩子。",
          dialogue_archetypes: "台词贴近人物处境，少废话多交锋。",
          banned_words: ["恐怖如斯", "不由得倒吸一口凉气"],
          exemplars: [
            {
              kind: "hook",
              ch: 0,
              text: "走廊尽头的应急灯忽然闪了两下。青年低头看去，门缝底下慢慢渗出半张被雨水泡软的旧剪报。",
            },
          ],
        },
      };
      set({ styleAssets: [created, ...s.styleAssets] });
      get().showToast(`联网蒸馏已入库：${created.name}`);
      return created;
    },

    previewStyleInSandbox: async ({ scenePrompt, assetId, useCurrentBook }) => {
      const s = get();
      if (s.dataSourceMode === "live") {
        return studioApi.runStyleSandbox({
          scene_prompt: scenePrompt,
          asset_id: assetId,
          use_current_book: useCurrentBook,
        });
      }
      const targetAsset = assetId ? s.styleAssets.find((a) => a.id === assetId) : undefined;
      const targetPov = useCurrentBook
        ? s.styleProfile.pov.includes("第一人称")
          ? "first"
          : "third"
        : targetAsset?.card.metrics.pov || "third";
      const quoteL = (useCurrentBook ? s.styleProfile.quoteStyle : targetAsset?.card.metrics.quote_style || "“”").includes("「")
        ? ["「", "」"]
        : ["“", "”"];
      const subj = targetPov === "first" ? "我" : "青年";
      const promptClean = scenePrompt.trim() || "雨夜旧驿站，两名昔日好友拔刀前最后一次对饮";
      const p1 = `风把檐角的残雨斜斜吹进门槛，火盆里的炭星啪地爆开一点微光。围绕「${promptClean.slice(0, 22)}」，${subj}按住桌沿那只粗瓷酒碗，指节冻得发白，却始终没有抬头。`;
      const p2 = `${quoteL[0]}喝完这碗，门外就没有旧交情了。${quoteL[1]}对面的人把刀鞘往长凳上一横，声音轻得像落在灰里的雪，${quoteL[0]}你现在回头还来得及。${quoteL[1]}`;
      const p3 = `${subj}端起冷酒一饮而尽，瓷底磕在木桌上，发出一声极脆的轻响。`;
      return {
        scene_prompt: promptClean,
        text: [p1, p2, p3].join("\n\n"),
        paragraphs: [p1, p2, p3],
        craft_note: `严格对齐${targetAsset ? `「${targetAsset.name}」` : "本书档案"}的${targetPov === "first" ? "第一人称" : "第三人称"}视角、${quoteL[0]}${quoteL[1]}引号与短段收束节奏。`,
        actual_metrics: {
          pov: targetPov,
          quote_style: `${quoteL[0]}${quoteL[1]}`,
          avg_para_chars: Math.round((p1.length + p2.length + p3.length) / 3),
          short_para_ratio: 0.33,
        },
        target_metrics: targetAsset?.card.metrics || {
          pov: targetPov,
          avg_para_chars: s.styleProfile.avgParaChars,
          short_para_ratio: s.styleProfile.shortParaRatio,
        },
        used_exemplars: (targetAsset?.card.exemplars || s.styleProfile.exemplars).slice(0, 2),
      };
    },

    toggleDataSourceMode: async () => {
      const s = get();
      if (s.dataSourceMode === "live") {
        // 切回离线：恢复连上之前那本演示书（Live 的数据不留在 state 里，免得和演示数据混在一起）
        liveEvents?.close();
        liveEvents = null;
        if (refreshTimer) clearTimeout(refreshTimer);
        refreshTimer = null;
        refreshPending = false;
        const back = s.bookSnapshots[s.mockBookIdBeforeLive || "zhushuang"] || s.bookSnapshots.zhushuang;
        set({
          dataSourceMode: "mock",
          liveConnected: false,
          liveSnapshot: null,
          chapterSeq: {},
          liveStreamOk: false,
          liveRunner: { running: false, stage: "", error: null },
          bookshelf: summarizeBookshelf(s.bookSnapshots),
          ...snapshotFields(back),
          selectedEntityId: back.entities[0]?.id || null,
          highlightedPid: null,
          focusedIssueId: null,
        });
        get().showToast("已切回内置离线多书架演示引擎");
        return;
      }
      try {
        await studioApi.getState();   // 先探活：连不上就保持离线，什么都不动
      } catch {
        get().showToast(`未检测到 FastAPI 后端（${studioApi.baseUrl}），保持内置多书架引擎运行`);
        return;
      }
      // 演示书的当前进度先存起来，切回离线时原样恢复
      set({
        bookSnapshots: { ...s.bookSnapshots, [s.activeBookId]: captureCurrentSnapshot(s) },
        mockBookIdBeforeLive: s.activeBookId,
        dataSourceMode: "live",
      });
      try {
        await get().hydrateLive();
        subscribeLiveEvents(set, get);
        const styleRes = await studioApi.listStyles().catch(() => null);
        if (styleRes) set({ styleAssets: styleRes.assets, embedConfigured: styleRes.embed_configured });
        get().showToast(`已连接本地 FastAPI 书架 ${studioApi.baseUrl}（当前：《${get().bookTitle}》）`);
      } catch (e) {
        set({ dataSourceMode: "mock", liveConnected: false });
        get().showToast(`读取后端工程失败：${e instanceof Error ? e.message : "未知错误"}`);
      }
    },

    hydrateLive: async ({ keepCh = false } = {}) => {
      const [remote, snap, projRes] = await Promise.all([
        studioApi.getState(),
        studioApi.getSnapshot(),
        studioApi.listProjects().catch(() => null),
      ]);
      const s0 = get();
      const sameBook = s0.liveConnected && s0.activeBookId === remote.project_id;
      const ch = keepCh && sameBook && snap.chapters.some((c) => c.ch === s0.activeCh) ? s0.activeCh : activeChapterOf(snap);
      const vid = versionFor(snap, ch);
      const bundle = vid ? await studioApi.getVersion(vid) : null;
      const s = get();
      if (s.dataSourceMode !== "live") return;   // 等待期间切回了离线
      // 已缓存的版本里带着问题单状态、抽取结果，这些会变（裁定、补审），所以每次刷新只留刚拉的这一份
      const prev = sameBook ? { ...captureCurrentSnapshot(s), versionsMap: {} } : null;
      const book = liveBookSnapshot(remote.project_id, snap, ch, bundle, prev);
      // 跟着状态机走、且它换了状态（例如设定集批准后到了粗纲审批）：视图也换到这个状态对应的文档
      if (!keepCh && prev && s.liveSnapshot?.machine.state !== snap.machine.state) {
        book.centerView = viewFromMachine(snap.machine.state);
      }
      // 刷新前后还是同一章的同一版本：作者正在做的选择（采纳哪条修改、勾哪些回灌项）和本地改动不能被冲掉
      const shownVid = s.liveSnapshot ? versionFor(s.liveSnapshot, s.activeCh) : null;
      const sameCanvas = sameBook && s.activeCh === ch && !!vid && shownVid === vid;
      // 作者正在改的细纲：状态机还停在这一章的 AWAIT_PLAN 就保留本地版本（批准 / 退回时才提交）
      const planCh = s.livePlanDirty;
      const localPlan =
        sameBook && planCh !== null && snap.machine.state === "AWAIT_PLAN" && snap.machine.ch === planCh
          ? s.chapters.find((c) => c.ch === planCh)?.plan
          : null;
      if (localPlan) {
        book.chapters = book.chapters.map((c) => (c.ch === planCh ? { ...c, plan: localPlan } : c));
        if (ch === planCh && !bundle) book.activeScenes = localPlan.scenes;
      }
      const keepUi = sameCanvas
        ? {
            issueChoices: { ...book.issueChoices, ...s.issueChoices },
            canonCheckedKeys: { ...book.canonCheckedKeys, ...s.canonCheckedKeys },
            workingParagraphs: s.workingParagraphs,
          }
        : {};
      set({
        ...snapshotFields(book),
        ...keepUi,
        dataSourceMode: "live",
        liveConnected: true,
        liveSnapshot: snap,
        chapterSeq: snap.seq,
        gateMode: snap.gates ? (snap.gates.plan === "manual" ? "gated" : "auto") : snap.gate_mode,
        livePlanDirty: localPlan ? planCh : null,
        ...(sameBook ? {} : { selectedEntityId: book.entities[0]?.id || null, highlightedPid: null, focusedIssueId: null }),
        ...(projRes?.projects?.length
          ? {
              bookshelf: projRes.projects.map((p) => ({
                id: p.id,
                title: p.title,
                genreTag: `本地库 (${p.finals_count}/${p.n_chapters}章)`,
                state: p.state,
                writtenChs: p.finals_count,
                nChapters: p.n_chapters,
                onboardMode: (p.onboard?.mode as OnboardInfo["mode"]) || null,
              })),
            }
          : {}),
      });
    },

    refreshLive: ({ follow = false } = {}) => {
      if (get().dataSourceMode !== "live") return;
      if (refreshTimer) clearTimeout(refreshTimer);
      // 一步推进常常连着几条事件（状态、版本、推进器结束），攒 300ms 再拉一次
      refreshTimer = setTimeout(async () => {
        refreshTimer = null;
        if (refreshInFlight) {
          refreshPending = true;   // 正在拉：拉完再补一次，保证最后一次变化一定被看到
          return;
        }
        refreshInFlight = true;
        try {
          await get().hydrateLive({ keepCh: !follow });
        } catch {
          // 后端暂时不可达：保留当前画面，等下一条事件或下一次动作再刷
        } finally {
          refreshInFlight = false;
          if (refreshPending) {
            refreshPending = false;
            get().refreshLive({ follow });
          }
        }
      }, 300);
    },

    saveLiveEdits: async () => {
      const s = get();
      const saved = savedParagraphs(s);
      const ch = s.activeCh;
      if (s.dataSourceMode !== "live" || !saved || !s.liveSnapshot) return;
      const patches = paragraphPatches(saved, s.workingParagraphs);
      const n = Object.keys(patches).length;
      if (!n) {
        get().showToast("没有需要保存的修改");
        return;
      }
      const m = s.liveSnapshot.machine;
      const chMeta = s.chapters.find((c) => c.ch === ch);
      // 和后端 Studio.edit 的判断一致：状态机正在处理这一章 → 生成在途新版本；否则改定稿 → 新定稿并重新抽取
      const inFlight = m.ch === ch && !["NEXT", "DONE"].includes(m.state) && !!m.version;
      if (s.liveRunner.running) {
        get().showToast(`后端正在处理（${s.liveRunner.stage || "推进状态机"}），等它停下再保存`);
        return;
      }
      if (inFlight && !["CHECK", "AWAIT_HUMAN"].includes(m.state)) {
        get().showToast(`第 ${ch} 章正在流程中（${m.state}），只能在初稿待审（CHECK）或审校等待（AWAIT_HUMAN）时改正文`);
        return;
      }
      if (!inFlight && !chMeta?.final) {
        get().showToast("这一章还没有可改的版本");
        return;
      }
      const r = await liveCall(
        set,
        get,
        inFlight ? "保存修改" : "保存修改并重新抽取设定",
        () => studioApi.editChapter(ch, patches),
        {
          ok: (res) =>
            inFlight
              ? `已保存为 v${res.version}（改动 ${n} 段）${m.state === "AWAIT_HUMAN" ? "，正在按新正文重新检测" : ""}`
              : `已保存为第 ${ch} 章新定稿 v${res.version}（改动 ${n} 段），并已重新抽取本章设定`,
          follow: false,
        }
      );
      // 审校等待中改了正文：旧版本上的问题单不再适用，按后端约定（decision = recheck）让它重新检测
      if (r && inFlight && m.state === "AWAIT_HUMAN") {
        await studioApi.runnerStep("until_gate").catch((e) => get().showToast(`触发重新检测失败：${errText(e)}`));
      }
    },

    discardLiveEdits: () => {
      const saved = savedParagraphs(get());
      if (!saved) return;
      set({ workingParagraphs: deepClone(saved), baseParagraphs: deepClone(saved), manuscriptMode: "prose" });
      get().showToast("已放弃本地修改，回到已保存的版本");
    },

    loadLiveChapter: async (ch) => {
      const snap = get().liveSnapshot;
      if (!snap || get().dataSourceMode !== "live") return;
      const vid = versionFor(snap, ch);
      let bundle: VersionBundle | null = vid ? get().versionsMap[String(vid)] || null : null;
      if (vid && !bundle) {
        try {
          bundle = await studioApi.getVersion(vid);
        } catch {
          get().showToast(`读取第 ${ch} 章 v${vid} 失败：后端未响应`);
          return;
        }
      }
      if (get().activeCh !== ch && get().liveSnapshot !== snap) return;   // 等待期间又切走 / 刷新了
      const chMeta = snap.chapters.find((c) => c.ch === ch);
      // 状态机正在处理的章显示它的真实阶段；别的章：定稿过的看回灌结果，没写的停在细纲
      const stage = snap.machine.ch === ch ? stageFromMachine(snap.machine.state) : chMeta?.final ? "canon" : "plan";
      set({
        activeCh: ch,
        centerView: "chapter",
        pipelineStage: stage,
        manuscriptMode: "prose",
        activeScenes: bundle ? bundle.scenes : chMeta?.plan?.scenes || [],
        versionsMap: bundle ? { ...get().versionsMap, [String(bundle.meta.id)]: bundle } : get().versionsMap,
        highlightedPid: null,
        focusedIssueId: null,
        ...canvasFromBundle(bundle),
      });
    },
  };
});
