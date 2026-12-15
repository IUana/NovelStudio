"use client";

import React from "react";
import Image from "next/image";
import {
  BookOpen,
  Clapperboard,
  Compass,
  FileEdit,
  ShieldCheck,
  DatabaseZap,
  Maximize2,
  Minimize2,
  ChevronDown,
  RotateCcw,
  Radio,
  LibraryBig,
  BookPlus,
  Download,
  Sparkles,
  Pause,
  Play,
} from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";
import { DemoPresetId, PipelineStage } from "@/types/studio";
import { Badge } from "@/components/ui/badge";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  Switch,
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/primitives";
import { cn } from "@/lib/utils";

const STAGES: Array<{
  id: PipelineStage;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "plan", label: "规划", icon: Compass },
  { id: "draft", label: "写稿", icon: FileEdit },
  { id: "review", label: "审校", icon: ShieldCheck },
  { id: "canon", label: "回灌", icon: DatabaseZap },
];

const ZHUSHUANG_PRESETS: Array<{ id: DemoPresetId; title: string; desc: string }> = [
  {
    id: "ch6-plan",
    title: "从第 1 步跑通 · 第 6 章规划→写稿→审校→回灌→下一章",
    desc: "完整体验单章四步推进与定稿后开启第 7 章",
  },
  {
    id: "ch6-review",
    title: "审校高光 · 第 6 章分句 Diff 与冲突溯源",
    desc: "牧千秋坐化硬伤 + 药膏天数冲突 + 老周旧身份拍板",
  },
  {
    id: "ch6-canon",
    title: "定稿回灌 · 第 6 章 CanonDiff 勾选入库",
    desc: "勾选 16 条槽位增量、4 条伏笔推进与 D9 护栏拦截",
  },
  {
    id: "ch30-finale",
    title: "全本解锁 · 第 30 章终章审阅与 30 章漫游",
    desc: "解锁全书 1–30 章正文与时态滑块",
  },
  {
    id: "impact-sweep",
    title: "改设定 · 跨章连锁影响分析 (Impact Sweep)",
    desc: "修改洛七白鸦烙印左右腕后单向扫描修复后文",
  },
];

/** 后端写作预设 → 顶栏开关旁的标签（gates.py PRESETS） */
const PRESET_LABEL: Record<string, string> = {
  collab: "把控",
  autopilot: "自动",
  classic: "经典",
  custom: "自定义",
  batch: "批处理",
};

export function TopCapsuleBar() {
  const {
    activeBookId,
    bookshelf,
    switchBook,
    openLauncher,
    setExportModalOpen,
    bookTitle,
    activeCh,
    chapters,
    workspaceMode,
    setWorkspaceMode,
    zenMode,
    toggleZenMode,
    gateMode,
    setGateMode,
    pipelineStage,
    setPipelineStage,
    machineState,
    activeIssues,
    canonCommittedChs,
    activePreset,
    loadPreset,
    dataSourceMode,
    toggleDataSourceMode,
    onboardInfo,
    setCenterView,
    liveRunner,
    liveStreamOk,
    liveBusy,
    liveSnapshot,
    setLivePaused,
  } = useStudioStore();
  const livePaused = dataSourceMode === "live" && !!liveSnapshot?.paused;

  // Live 下按后端真实生效的预设显示：开关只表示「是不是人机协作」，经典 / 自定义 / 批处理单独标出来
  const livePreset = dataSourceMode === "live" ? liveSnapshot?.preset : undefined;
  const modeChecked = livePreset ? livePreset === "collab" : gateMode === "gated";
  const modeLabel = livePreset ? PRESET_LABEL[livePreset] ?? livePreset : gateMode === "gated" ? "把控" : "自动";

  const openBlockingCount = activeIssues.filter(
    (i) => i.status === "open" && i.action !== "drop" && i.action !== "none"
  ).length;
  const activeChMeta = chapters.find((c) => c.ch === activeCh);
  const isChFinal = canonCommittedChs.includes(activeCh) || Boolean(activeChMeta?.final);

  const stageOrder: PipelineStage[] = ["plan", "draft", "review", "canon"];
  const curIdx = stageOrder.indexOf(pipelineStage);

  const stateBadgeVariant =
    machineState.startsWith("AWAIT")
      ? "amber"
      : machineState === "FINALIZED" || machineState === "DONE"
      ? "sage"
      : "default";

  return (
    <header className="relative z-30 flex h-13 shrink-0 items-center justify-between px-3 pt-1.5 pb-1">
      <div className="flex w-full items-center justify-between gap-2 overflow-x-auto rounded-2xl border border-black/[0.07] bg-white/90 px-2.5 py-1.5 shadow-[0_2px_12px_rgba(38,35,30,0.045)] backdrop-blur-md">
        {/* Left: Brand Mark + Multi-Book Switcher + New/Continuation Button + View Switch */}
        <div className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
          {/* NovelStudio Brand Mark */}
          <Tooltip>
            <TooltipTrigger asChild>
              <button
                onClick={() => {
                  setWorkspaceMode("writer");
                  setCenterView("chapter");
                }}
                aria-label="NovelStudio"
                className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-xl border border-black/[0.08] bg-[#F6F5F0] p-1 transition-colors hover:bg-[#EFECE4] cursor-pointer"
              >
                <Image
                  src="/logo-mark.png"
                  alt="NovelStudio"
                  width={20}
                  height={20}
                  className="h-5 w-5 object-contain"
                  priority
                />
              </button>
            </TooltipTrigger>
            <TooltipContent>NovelStudio · 返回当前章节写作台</TooltipContent>
          </Tooltip>

          {/* Bookshelf Switcher Dropdown */}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-black/[0.08] bg-[#FAF9F6] px-2.5 py-1 text-xs font-semibold text-[#26231E] transition-colors hover:bg-[#F2EFE9] cursor-pointer">
                <LibraryBig className="h-3.5 w-3.5 shrink-0 text-[#5654C7]" />
                <span>《{bookTitle}》</span>
                <ChevronDown className="h-3 w-3 shrink-0 text-[#8E887E]" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-[350px]">
              <div className="flex items-center justify-between px-2.5 py-1.5">
                <span className="text-[11px] font-semibold text-[#8E887E]">
                  我的书架（共 {bookshelf.length} 部作品）
                </span>
                <button
                  onClick={() => setExportModalOpen(true)}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-[#5654C7] hover:underline cursor-pointer"
                >
                  <Download className="h-3 w-3" />
                  导出当前书
                </button>
              </div>
              <DropdownMenuSeparator />

              {bookshelf.map((b) => (
                <DropdownMenuItem
                  key={b.id}
                  onClick={() => switchBook(b.id)}
                  className={cn(
                    "flex items-center justify-between gap-2 py-2",
                    b.id === activeBookId && "bg-[#EEF0FC]/75"
                  )}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="truncate font-serif text-xs font-bold text-[#26231E]">
                        《{b.title}》
                      </span>
                      {b.id === activeBookId && (
                        <span className="rounded-full bg-[#5654C7] px-1.5 py-0 text-[9.5px] text-white">
                          当前
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] text-[#7A746B]">
                      {b.genreTag} · 已定稿 {b.writtenChs}/{b.nChapters} 章
                    </div>
                  </div>
                  <Badge
                    variant={b.state === "AWAIT_ONBOARD" ? "amber" : "neutral"}
                    className="shrink-0 font-mono text-[10px]"
                  >
                    {b.state === "AWAIT_ONBOARD" ? "待接管续写" : b.state}
                  </Badge>
                </DropdownMenuItem>
              ))}

              <DropdownMenuSeparator />
              <DropdownMenuItem
                onClick={() => openLauncher("continue")}
                className="py-2 font-medium text-[#4745B3]"
              >
                <BookPlus className="h-3.5 w-3.5 text-[#5654C7]" />
                <span>+ 导入未完残稿续写 / 导入提纲 / 开新书…</span>
              </DropdownMenuItem>

              {activeBookId === "zhushuang" && dataSourceMode !== "live" && (
                <>
                  <DropdownMenuSeparator />
                  <div className="px-2.5 py-1 text-[10.5px] font-medium text-[#8E887E]">
                    《逐霜》内置快捷演示切面
                  </div>
                  {ZHUSHUANG_PRESETS.map((p) => (
                    <DropdownMenuItem
                      key={p.id}
                      onClick={() => loadPreset(p.id)}
                      className="flex flex-col items-start gap-0.5 py-1.5"
                    >
                      <span className="text-xs font-medium text-[#3B3730]">{p.title}</span>
                      <span className="text-[10.5px] text-[#8E887E] whitespace-normal leading-tight">
                        {p.desc}
                      </span>
                    </DropdownMenuItem>
                  ))}
                  <DropdownMenuItem
                    onClick={() => loadPreset(activePreset)}
                    className="text-xs text-[#5654C7]"
                  >
                    <RotateCcw className="h-3 w-3" />
                    <span>重置当前演示状态</span>
                  </DropdownMenuItem>
                </>
              )}
            </DropdownMenuContent>
          </DropdownMenu>

          {/* Prominent Quick New / Continuation Entry */}
          <Tooltip>
            <TooltipTrigger asChild>
              <button
                onClick={() => openLauncher("continue")}
                className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border border-[#5654C7]/25 bg-[#EEF0FC]/80 px-2.5 py-1 text-xs font-medium text-[#4745B3] transition-colors hover:bg-[#E2E5FA] cursor-pointer"
              >
                <BookPlus className="h-3.5 w-3.5 shrink-0" />
                <span>新书 / 续写</span>
              </button>
            </TooltipTrigger>
            <TooltipContent>
              支持一句话灵感开新书、上传/粘贴未写完的小说残稿续写、或导入提纲重构思
            </TooltipContent>
          </Tooltip>

          <div className="h-4 w-px shrink-0 bg-black/[0.08]" />

          {/* Writer / Director View Switch */}
          <div className="inline-flex shrink-0 items-center rounded-xl bg-[#F2EFE9] p-0.5 border border-black/[0.05]">
            <button
              onClick={() => setWorkspaceMode("writer")}
              className={cn(
                "inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-[9px] px-2 py-1 text-xs font-medium transition-all cursor-pointer",
                workspaceMode === "writer"
                  ? "bg-white text-[#26231E] shadow-[0_1px_3px_rgba(38,35,30,0.09)]"
                  : "text-[#6E685F] hover:text-[#26231E]"
              )}
            >
              <BookOpen className="h-3.5 w-3.5 shrink-0 text-[#5654C7]" />
              <span>写作台</span>
            </button>
            <button
              onClick={() => setWorkspaceMode("director")}
              className={cn(
                "inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-[9px] px-2 py-1 text-xs font-medium transition-all cursor-pointer",
                workspaceMode === "director"
                  ? "bg-white text-[#26231E] shadow-[0_1px_3px_rgba(38,35,30,0.09)]"
                  : "text-[#6E685F] hover:text-[#26231E]"
              )}
            >
              <Clapperboard className="h-3.5 w-3.5 shrink-0 text-[#5654C7]" />
              <span>导演台</span>
            </button>
          </div>
        </div>

        {/* Center: Onboard Gate Banner OR 4-Stage Chapter Pipeline */}
        {onboardInfo && !onboardInfo.approved ? (
          <button
            onClick={() => setCenterView("onboard")}
            className="flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-[#D97706]/25 bg-[#FEF5E7] px-2.5 py-1 text-[11.5px] font-medium text-[#9A5B13] hover:bg-[#FDE9C9] cursor-pointer"
          >
            <Sparkles className="h-3.5 w-3.5 shrink-0" />
            <span>
              续写接管待确认（前 {onboardInfo.writtenCh} 章已导入 → 第 {onboardInfo.startCh}–{onboardInfo.nChapters} 章）
            </span>
          </button>
        ) : (
          <div className="flex shrink-0 items-center gap-0.5 whitespace-nowrap rounded-xl bg-[#F7F6F3] px-1.5 py-1 border border-black/[0.05]">
            <span className="mr-0.5 shrink-0 px-1 text-[11px] font-medium text-[#6E685F] whitespace-nowrap">
              第{activeCh}章
            </span>
            {STAGES.map((stage, idx) => {
              const Icon = stage.icon;
              const isActive = pipelineStage === stage.id;
              const isDone = isChFinal || idx < curIdx;

              return (
                <React.Fragment key={stage.id}>
                  <button
                    onClick={() => setPipelineStage(stage.id)}
                    className={cn(
                      "group relative inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg px-1.5 py-0.5 text-[11.5px] font-medium transition-all cursor-pointer",
                      isActive
                        ? "bg-[#5654C7] text-white shadow-xs"
                        : isDone
                        ? "text-[#2E6B47] hover:bg-black/[0.04]"
                        : "text-[#7A746B] hover:bg-black/[0.04] hover:text-[#26231E]"
                    )}
                  >
                    <span
                      className={cn(
                        "h-1.5 w-1.5 shrink-0 rounded-full",
                        isActive
                          ? "bg-white"
                          : isDone
                          ? "bg-[#388E5A]"
                          : "bg-[#C7C1B7]"
                      )}
                    />
                    <Icon className="h-3 w-3 shrink-0 opacity-90" />
                    <span>{stage.label}</span>
                    {stage.id === "review" && openBlockingCount > 0 && (
                      <span
                        className={cn(
                          "ml-0.5 inline-flex h-4 min-w-4 shrink-0 items-center justify-center rounded-full px-1 text-[10px] font-semibold",
                          isActive
                            ? "bg-white/25 text-white"
                            : "bg-[#FEF5E7] text-[#9A5B13] border border-[#9A5B13]/20"
                        )}
                      >
                        {openBlockingCount}
                      </span>
                    )}
                  </button>
                  {idx < STAGES.length - 1 && (
                    <span className="text-[10px] text-[#C4BEB3] select-none">→</span>
                  )}
                </React.Fragment>
              );
            })}

            <div className="mx-1 hidden xl:block h-3.5 w-px shrink-0 bg-black/[0.08]" />

            <Tooltip>
              <TooltipTrigger asChild>
                <div className="hidden xl:flex shrink-0 items-center gap-1 px-1 whitespace-nowrap">
                  <span className="text-[11px] text-[#6E685F]">
                    {modeLabel}
                  </span>
                  <Switch
                    checked={modeChecked}
                    onCheckedChange={(checked) => setGateMode(checked ? "gated" : "auto")}
                  />
                </div>
              </TooltipTrigger>
              <TooltipContent>
                {livePreset && livePreset !== "collab" && livePreset !== "autopilot" && (
                  <span className="block mb-1">
                    {livePreset === "classic"
                      ? "当前是「经典」模式（CLI 新建或没选过模式的老工程）：只有设定集和粗纲等你批，细纲和回灌自动放行，章节会一路往下写，遇到高危问题才停。"
                      : `当前是「${modeLabel}」模式。`}
                    打开开关切到人机协作。
                  </span>
                )}
                随时可切换。「把控」：在细纲批准与回灌勾选处停机确认；「自动」：当前及后续常规审批点自动放行，审校高危冲突、修订耗尽时仍会停下等你。
              </TooltipContent>
            </Tooltip>
          </div>
        )}

        {/* Right: Machine Status Badge + Source Toggle + Zen Mode */}
        <div className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
          <Badge variant={stateBadgeVariant} className="shrink-0 whitespace-nowrap font-mono text-[11px]">
            <span
              className={cn(
                "h-1.5 w-1.5 shrink-0 rounded-full",
                stateBadgeVariant === "amber"
                  ? "bg-[#D97706]"
                  : stateBadgeVariant === "sage"
                  ? "bg-[#225B3A]"
                  : "bg-[#5654C7]"
              )}
            />
            {machineState}
          </Badge>

          <Tooltip>
            <TooltipTrigger asChild>
              <button
                onClick={() => toggleDataSourceMode()}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border px-2 py-1 text-[11px] font-mono transition-colors cursor-pointer",
                  dataSourceMode === "live"
                    ? "border-[#225B3A]/25 bg-[#E6F2EA] text-[#225B3A]"
                    : "border-black/[0.07] bg-[#FAF9F6] text-[#7A746B] hover:text-[#26231E]"
                )}
              >
                <Radio className="h-3 w-3 shrink-0" />
                <span className="hidden 2xl:inline">{dataSourceMode === "live" ? "Live" : "内置库"}</span>
              </button>
            </TooltipTrigger>
            <TooltipContent>
              {dataSourceMode === "live"
                ? `已连接后端${liveStreamOk ? "（实时同步中）" : "（实时通道断开，重连中…）"}；点击切回离线演示。`
                : "双模切换：默认使用离线多书架引擎零依赖运行；点击可连接本地 8765 端口 FastAPI 书架。"}
            </TooltipContent>
          </Tooltip>

          {/* 暂停 / 继续：后台在连续推进时可以叫停（当前这一步做完后停）；暂停中一直显示「继续」 */}
          {dataSourceMode === "live" && (livePaused || liveRunner.running) && (
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  onClick={() => setLivePaused(!livePaused)}
                  disabled={!!liveBusy}
                  className={cn(
                    "inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border px-2 py-1 text-[11px] transition-colors cursor-pointer disabled:opacity-50",
                    livePaused
                      ? "border-[#9A5B13]/30 bg-[#FEF5E7] text-[#9A5B13] hover:bg-[#FCEBD0]"
                      : "border-black/[0.08] bg-white text-[#4A453E] hover:bg-[#F5F3EE]"
                  )}
                >
                  {livePaused ? <Play className="h-3 w-3 shrink-0" /> : <Pause className="h-3 w-3 shrink-0" />}
                  {livePaused ? "已暂停 · 继续" : "暂停"}
                </button>
              </TooltipTrigger>
              <TooltipContent>
                {livePaused
                  ? "后台推进已暂停。点击继续：从停下的地方接着跑，到下一个要你确认的审批点停下。"
                  : "暂停后台推进：正在调用模型的这一步做完后停下，不再往下走。也可以在副驾对话里说「暂停 / 继续」。"}
              </TooltipContent>
            </Tooltip>
          )}

          {dataSourceMode === "live" && (liveRunner.running || liveBusy) && (
            <span
              className="inline-flex max-w-[220px] shrink-0 items-center gap-1 truncate rounded-lg border border-[#B7791F]/25 bg-[#FDF6E7] px-2 py-1 text-[11px] text-[#8A5A12]"
              title={liveBusy || liveRunner.stage}
            >
              <span className="h-1.5 w-1.5 shrink-0 animate-pulse rounded-full bg-[#B7791F]" />
              {liveBusy ? `正在请求后端：${liveBusy}…` : `后端处理中：${liveRunner.stage || "推进状态机"}`}
            </span>
          )}

          <Tooltip>
            <TooltipTrigger asChild>
              <button
                onClick={toggleZenMode}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border px-2.5 py-1 text-xs font-medium transition-all cursor-pointer",
                  zenMode
                    ? "border-[#5654C7]/30 bg-[#EEF0FC] text-[#4745B3]"
                    : "border-black/[0.08] bg-white text-[#4A453E] hover:bg-[#F5F3EE]"
                )}
              >
                {zenMode ? (
                  <Minimize2 className="h-3.5 w-3.5 shrink-0" />
                ) : (
                  <Maximize2 className="h-3.5 w-3.5 shrink-0" />
                )}
                <span>禅模式</span>
              </button>
            </TooltipTrigger>
            <TooltipContent>一键收起左右侧栏，沉浸于 68ch 微暖纸张正文（快捷键 Ctrl + \）</TooltipContent>
          </Tooltip>
        </div>
      </div>
    </header>
  );
}
