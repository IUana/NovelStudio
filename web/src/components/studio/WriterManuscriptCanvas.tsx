"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  X,
  GitCompare,
  PenLine,
  MapPin,
  AlertTriangle,
  AtSign,
  Sparkles,
  ArrowRight,
  Filter,
  Compass,
  Plus,
  Trash2,
  Wand2,
  DatabaseZap,
  CheckCircle2,
  GitBranch,
  Send,
  ShieldX,
  BookOpen,
  Download,
  Library,
  Save,
} from "lucide-react";
import { canonCommitHint, currentLiveGate, liveEditCount, useStudioStore } from "@/store/useStudioStore";
import { buildChapterDiff } from "@/lib/diff";
import { entityLabel, getStateAfter } from "@/lib/canonEngine";
import { TelemetryBar } from "./TelemetryBar";
import { ApprovalTrail } from "./ApprovalTrail";
import { CanonRejectReasonSelect } from "./CanonRejectReason";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/primitives";
import { Entity } from "@/types/studio";
import { cn } from "@/lib/utils";

function AnnotatedProseText({
  text,
  entities,
  onSelectEntity,
}: {
  text: string;
  entities: Entity[];
  onSelectEntity: (ent: Entity) => void;
}) {
  const activeMainEntities = useMemo(
    () =>
      entities
        .filter((e) => e.status === "active" && e.name.length >= 2)
        .sort((a, b) => b.name.length - a.name.length)
        .slice(0, 26),
    [entities]
  );

  const segments = useMemo(() => {
    if (!activeMainEntities.length || !text) return [{ text, entity: null as Entity | null }];
    const escaped = activeMainEntities.map((e) =>
      e.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
    );
    const re = new RegExp(`(${escaped.join("|")})`, "g");
    const byName = new Map(activeMainEntities.map((e) => [e.name, e]));
    const parts = text.split(re);
    const seenInPara = new Set<string>();

    return parts.map((part) => {
      const ent = byName.get(part) || null;
      if (ent && !seenInPara.has(ent.id)) {
        seenInPara.add(ent.id);
        return { text: part, entity: ent };
      }
      return { text: part, entity: null };
    });
  }, [text, activeMainEntities]);

  return (
    <>
      {segments.map((seg, i) =>
        seg.entity ? (
          <span
            key={i}
            onClick={(e) => {
              e.stopPropagation();
              onSelectEntity(seg.entity!);
            }}
            title={`点击钉入上下文 @ · ${seg.entity.name} (${seg.entity.id})`}
            className="decoration-[#5654C7]/45 underline decoration-dashed underline-offset-4 hover:bg-[#EEF0FC]/80 hover:text-[#353399] rounded-xs px-0.5 transition-colors cursor-pointer"
          >
            {seg.text}
          </span>
        ) : (
          <React.Fragment key={i}>{seg.text}</React.Fragment>
        )
      )}
    </>
  );
}

export function WriterManuscriptCanvas() {
  const studio = useStudioStore();
  const {
    activeCh,
    nChapters,
    chapters,
    activeVersionLabel,
    baseParagraphs,
    workingParagraphs,
    activeScenes,
    activeIssues,
    manuscriptMode,
    setManuscriptMode,
    highlightedPid,
    jumpToParagraphAndIssue,
    updateParagraphText,
    splitParagraphAfter,
    addNewParagraph,
    aiPolishParagraph,
    resolveDiffHunk,
    resolveAllDiffHunks,
    entities,
    facts,
    canonCommittedChs,
    pinEntity,
    setRightTab,
    setCenterView,
    setExportModalOpen,
    spentChars,
    llmCalls,
    sessionsCount,
    activeContextPack,
    pipelineStage,
    setPipelineStage,
    generateChapterPlanForActiveCh,
    updateBeatText,
    addBeatToPlan,
    deleteBeatFromPlan,
    reviseBeatSheet,
    approveBeatSheetAndDraft,
    generateDraftByAI,
    startManualDraft,
    runCheckFromDraft,
    submitReviewAndAdvance,
    activeExtraction,
    canonCheckedKeys,
    toggleCanonCheck,
    canonRejectReasons,
    setCanonRejectReason,
    setAllCanonChecks,
    commitCanonWriteback,
    startNextChapter,
    showToast,
    dataSourceMode,
    saveLiveEdits,
    discardLiveEdits,
  } = studio;
  // Live：按钮按后端状态机此刻的审批点显示（本地的 pipelineStage 只决定看哪个面板）
  const live = dataSourceMode === "live";
  const gate = currentLiveGate(studio);
  const afterCanon = canonCommitHint(studio);
  const editCount = liveEditCount(studio);

  const [editingPid, setEditingPid] = useState<string | null>(null);
  const [onlyChangedDiff, setOnlyChangedDiff] = useState(false);
  const [planFeedback, setPlanFeedback] = useState("");
  const [newBeatText, setNewBeatText] = useState("");

  const [mentionState, setMentionState] = useState<{
    pid: string;
    atIndex: number;
    query: string;
    selectedIdx: number;
  } | null>(null);

  const paraRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const chMeta = chapters.find((c) => c.ch === activeCh);
  const nextChMeta = chapters.find((c) => c.ch === activeCh + 1);
  const priorCh = Math.max(0, activeCh - 1);
  const isChFinal = canonCommittedChs.includes(activeCh) || Boolean(chMeta?.final);
  // Live 下回灌审批时这一章已经定稿（FINALIZE 在 AWAIT_CANON 之前），所以不能用 isChFinal 判断
  const canonPending = live ? gate.atMachine && gate.state === "AWAIT_CANON" : pipelineStage === "canon" && !isChFinal;
  const nextLabel =
    live && !gate.atMachine ? `前往状态机所在的第 ${gate.machineCh} 章（${gate.state}）` : `开启第 ${activeCh + 1} 章规划`;

  useEffect(() => {
    if (highlightedPid && paraRefs.current[highlightedPid]) {
      paraRefs.current[highlightedPid]?.scrollIntoView({
        behavior: "smooth",
        block: "center",
      });
    }
  }, [highlightedPid, manuscriptMode]);

  useEffect(() => {
    if (editingPid && textareaRef.current) {
      const el = textareaRef.current;
      el.style.height = "auto";
      el.style.height = `${el.scrollHeight}px`;
    }
  }, [editingPid, workingParagraphs]);

  const diffRows = useMemo(
    () => buildChapterDiff(baseParagraphs, workingParagraphs),
    [baseParagraphs, workingParagraphs]
  );

  const pendingHunkCount = useMemo(
    () =>
      diffRows.reduce(
        (acc, r) => acc + r.tokens.filter((t) => t.kind === "change").length,
        0
      ),
    [diffRows]
  );

  const totalWordCount = useMemo(
    () => workingParagraphs.reduce((acc, p) => acc + p.text.length, 0),
    [workingParagraphs]
  );

  const issuesByPid = useMemo(() => {
    const map = new Map<string, typeof activeIssues>();
    for (const iss of activeIssues) {
      if (iss.status !== "open" || iss.action === "drop" || iss.action === "none") continue;
      for (const pid of iss.pids) {
        const list = map.get(pid) || [];
        list.push(iss);
        map.set(pid, list);
      }
    }
    return map;
  }, [activeIssues]);

  const mentionCandidates = useMemo(() => {
    if (!mentionState) return [];
    const q = mentionState.query.trim().toLowerCase();
    return entities
      .filter((e) => {
        if (!q) return e.status === "active";
        return (
          e.name.toLowerCase().includes(q) ||
          e.id.toLowerCase().includes(q) ||
          e.aliases.some((a) => a.toLowerCase().includes(q))
        );
      })
      .slice(0, 8);
  }, [entities, mentionState]);

  const insertMentionEntity = (ent: Entity) => {
    if (!mentionState) return;
    const para = workingParagraphs.find((p) => p.pid === mentionState.pid);
    if (!para) return;
    const before = para.text.slice(0, mentionState.atIndex);
    const after = para.text.slice(mentionState.atIndex + 1 + mentionState.query.length);
    const nextText = `${before}${ent.name}${after}`;
    updateParagraphText(para.pid, nextText);
    pinEntity(ent.id);
    setMentionState(null);
    showToast(`已引用设定「${ent.name}」并同步钉入右侧「上下文 @」面板`);
  };

  const sceneMetaById = useMemo(() => {
    const m = new Map<string, { locationName: string; charNames: string[] }>();
    for (const s of activeScenes) {
      m.set(s.id, {
        locationName: entityLabel(entities, s.location),
        charNames: s.characters.map((cid) => entityLabel(entities, cid)),
      });
    }
    return m;
  }, [activeScenes, entities]);

  const packTotalChars = activeContextPack.reduce((acc, s) => acc + s.chars, 0);
  const checkedCanonCount = Object.values(canonCheckedKeys).filter(Boolean).length;
  const totalCanonCheckable = Object.keys(canonCheckedKeys).length;

  return (
    <div className="relative flex h-full flex-col bg-[#FCFBF9] overflow-hidden select-text">
      {/* ==================== TOP CHAPTER WORKBENCH TOOLBAR ==================== */}
      <div className="z-20 flex shrink-0 items-center justify-between gap-2 border-b border-black/[0.05] bg-[#FCFBF9]/95 px-4 py-2 backdrop-blur-xs">
        <div className="flex items-center gap-2 min-w-0">
          <span className="shrink-0 whitespace-nowrap rounded-md bg-[#F2EFE9] px-2 py-0.5 text-[11px] font-medium text-[#5C574F]">
            {chMeta?.act || "正文卷"}
          </span>
          <h2 className="truncate font-serif text-sm font-semibold text-[#26231E]">
            第 {activeCh} 章 · {chMeta?.title || "未命名章节"}
          </h2>
          <span className="hidden md:inline truncate font-mono text-[11px] text-[#8E887E]">
            {activeVersionLabel}
            {totalWordCount > 0 ? ` · ${totalWordCount.toLocaleString()} 字` : ""}
          </span>
        </div>

        {/* Stage-Aware Primary Next-Step Action Controls */}
        <div className="flex shrink-0 items-center gap-2 whitespace-nowrap">
          {(pipelineStage === "draft" || pipelineStage === "review" || isChFinal) &&
            workingParagraphs.length > 0 && (
              <>
                {manuscriptMode === "diff" && pendingHunkCount > 0 && (
                  <button
                    onClick={() => setOnlyChangedDiff((v) => !v)}
                    className={cn(
                      "hidden lg:inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg px-2 py-1 text-[11px] transition-colors cursor-pointer",
                      onlyChangedDiff
                        ? "bg-[#EEF0FC] text-[#4745B3] font-medium"
                        : "text-[#7A746B] hover:bg-black/[0.04]"
                    )}
                  >
                    <Filter className="h-3 w-3 shrink-0" />
                    <span>仅看改动段</span>
                  </button>
                )}

                <div className="inline-flex shrink-0 items-center rounded-xl bg-[#EFECE6] p-0.5 border border-black/[0.05]">
                  <button
                    onClick={() => setManuscriptMode("prose")}
                    className={cn(
                      "inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-[9px] px-2.5 py-1 text-xs font-medium transition-all cursor-pointer",
                      manuscriptMode === "prose"
                        ? "bg-white text-[#26231E] shadow-2xs"
                        : "text-[#6E685F] hover:text-[#26231E]"
                    )}
                  >
                    <PenLine className="h-3 w-3 shrink-0" />
                    <span>正文</span>
                  </button>
                  <button
                    onClick={() => setManuscriptMode("diff")}
                    className={cn(
                      "inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-[9px] px-2.5 py-1 text-xs font-medium transition-all cursor-pointer",
                      manuscriptMode === "diff"
                        ? "bg-white text-[#26231E] shadow-2xs"
                        : "text-[#6E685F] hover:text-[#26231E]"
                    )}
                  >
                    <GitCompare className="h-3 w-3 shrink-0 text-[#5654C7]" />
                    <span>Diff 审查</span>
                    {pendingHunkCount > 0 && (
                      <span className="rounded-full bg-[#E6F2EA] px-1.5 py-0 text-[10px] font-semibold text-[#225B3A]">
                        {pendingHunkCount}
                      </span>
                    )}
                  </button>
                </div>
              </>
            )}

          {/* Live：本地改过的正文一次保存成一个新版本 */}
          {live && editCount > 0 && (
            <>
              <button
                onClick={discardLiveEdits}
                className="shrink-0 whitespace-nowrap rounded-lg px-2 py-1 text-[11px] text-[#7A746B] hover:bg-black/[0.04] cursor-pointer"
              >
                放弃修改
              </button>
              <Button size="sm" variant="sage" onClick={() => void saveLiveEdits()} disabled={gate.busy}>
                <Save className="h-3.5 w-3.5" />
                保存修改（{editCount} 段）
              </Button>
            </>
          )}

          {/* Explicit Next-Step CTA for Every Stage */}
          {(live ? gate.canApprovePlan : pipelineStage === "plan") && chMeta?.plan && (
            <Button size="sm" onClick={approveBeatSheetAndDraft}>
              批准细纲 → 进入写稿
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          )}

          {(live ? gate.canCheck : pipelineStage === "draft") && workingParagraphs.length > 0 && (
            <Button size="sm" onClick={runCheckFromDraft}>
              初稿完成 → 运行审校
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          )}

          {(live ? gate.canReview : pipelineStage === "review") && (
            <Button size="sm" onClick={submitReviewAndAdvance}>
              审校通过 → 进入回灌
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          )}

          {canonPending && (
            <Button
              size="sm"
              onClick={commitCanonWriteback}
              disabled={live && gate.busy}
              title={afterCanon ? `提交后：${afterCanon}` : undefined}
            >
              <DatabaseZap className="h-3.5 w-3.5" />
              确认回灌并定稿
            </Button>
          )}

          {(live ? gate.canNext || (!gate.atMachine && isChFinal) : isChFinal && activeCh < nChapters) && (
            <Button variant="sage" size="sm" onClick={startNextChapter}>
              {nextLabel}
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          )}
        </div>
      </div>

      {/* ==================== SCROLLABLE MAIN CANVAS ==================== */}
      <div
        className="flex-1 overflow-y-auto px-6 py-7 md:px-10"
        onClick={() => {
          setEditingPid(null);
          setMentionState(null);
        }}
      >
        <div className="mx-auto w-full max-w-[68ch]">
          {/* Collapsed 1-Line Monospace Engineering Telemetry */}
          <TelemetryBar
            className="mb-3"
            summary={`task:ch${activeCh}-${pipelineStage} · 累计 ${(
              spentChars / 10000
            ).toFixed(1)}w 字符 · ContextPack ${packTotalChars.toLocaleString()}/10,000 字`}
            details={[
              { label: "当前阶段", value: `第 ${activeCh} 章 · ${pipelineStage.toUpperCase()}` },
              { label: "累计模型调用", value: `${llmCalls} 次 / ${sessionsCount} 个隔离 Session` },
              {
                label: "前文生效事实约束",
                value: `${getStateAfter(facts, priorCh).length} 条槽位`,
              },
              {
                label: "故事内时间锚点",
                value: `第 ${chMeta?.story_day ?? chMeta?.plan?.story_day ?? activeCh} 天`,
              },
            ]}
          />

          {/* 审批留痕与补审入口（D34），只在 Live 且有留痕时出现 */}
          <ApprovalTrail ch={activeCh} />

          {/* ==================== NEXT CHAPTER RELAY BANNER (SHOWN WHENEVER CHAPTER IS FINALIZED) ==================== */}
          {isChFinal && !canonPending && (
            <div
              onClick={(e) => e.stopPropagation()}
              className="mb-7 rounded-3xl border border-[#225B3A]/22 bg-gradient-to-br from-[#E6F2EA]/85 via-white to-[#EEF0FC]/55 p-5 shadow-[0_6px_24px_rgba(34,91,58,0.06)] space-y-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#225B3A]">
                  <CheckCircle2 className="h-4 w-4" />
                  第 {activeCh} 章《{chMeta?.title}》已定稿并写入 Canon 时态设定库
                </span>
                <div className="flex items-center gap-1.5">
                  <Button
                    variant="outline"
                    size="xs"
                    onClick={() => setCenterView("knowledge")}
                  >
                    <Library className="h-3 w-3" />
                    查看时态设定库
                  </Button>
                  <Button
                    variant="outline"
                    size="xs"
                    onClick={() => setExportModalOpen(true)}
                  >
                    <Download className="h-3 w-3" />
                    导出成书
                  </Button>
                </div>
              </div>

              {activeCh < nChapters && nextChMeta ? (
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-2xl bg-white/90 p-3.5 border border-black/[0.06]">
                  <div className="min-w-0 space-y-0.5">
                    <div className="text-xs font-semibold text-[#26231E]">
                      下一章接力：第 {activeCh + 1} 章《{nextChMeta.title}》
                    </div>
                    <p className="line-clamp-2 text-[11.5px] text-[#6E685F]">
                      {nextChMeta.outline_summary}
                    </p>
                  </div>
                  <Button
                    className="shrink-0"
                    onClick={startNextChapter}
                    disabled={live && gate.atMachine && !gate.canNext}
                  >
                    {live && !gate.atMachine ? nextLabel : `立即开启第 ${activeCh + 1} 章规划与写作`}
                    <ArrowRight className="h-4 w-4" />
                  </Button>
                </div>
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-white/90 p-3.5 text-xs font-medium text-[#225B3A]">
                  <span>全书共 {nChapters} 章已全部完成定稿！可点击右上角「导出成书」下载整本 .md / .txt。</span>
                  {live && gate.state === "DONE" && (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => {
                        studio.setWorkspaceMode("director");
                        setCenterView("series");
                      }}
                    >
                      写续作 / 前传：去连载管理新开一部
                    </Button>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Chapter Heading */}
          <header className="mb-7 border-b border-black/[0.06] pb-5">
            <div className="mb-2 flex items-center gap-2 text-xs text-[#8E887E]">
              <span>{chMeta?.act || "正文卷"}</span>
              <span>·</span>
              <span>故事时间：第 {chMeta?.story_day ?? chMeta?.plan?.story_day ?? activeCh} 日</span>
              <Badge variant={isChFinal ? "sage" : "default"} className="ml-1">
                {isChFinal
                  ? "已定稿"
                  : pipelineStage === "plan"
                  ? "第 1 步：细纲规划"
                  : pipelineStage === "draft"
                  ? "第 2 步：正文写稿"
                  : pipelineStage === "review"
                  ? "第 3 步：审校修订"
                  : "第 4 步：状态回灌"}
              </Badge>
            </div>
            <h1 className="font-serif text-2xl font-bold tracking-tight text-[#1F1C18] sm:text-[26px]">
              第{activeCh}章　{chMeta?.title}
            </h1>
            {chMeta?.outline_summary && (
              <p className="mt-2.5 text-xs leading-relaxed text-[#6E685F] bg-[#F7F6F3] rounded-xl px-3.5 py-2.5 border border-black/[0.04]">
                <strong className="text-[#3B3730]">本章粗纲目标：</strong>
                {chMeta.outline_summary}
              </p>
            )}
          </header>

          {/* =====================================================================
              STAGE 1: PLANNING WORKBENCH (`pipelineStage === "plan"`)
             ===================================================================== */}
          {pipelineStage === "plan" && (
            <div onClick={(e) => e.stopPropagation()} className="space-y-5 pb-24">
              {!chMeta?.plan ? (
                <div className="rounded-3xl border border-dashed border-[#5654C7]/35 bg-white p-8 text-center shadow-2xs space-y-3">
                  <span className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl bg-[#EEF0FC] text-[#5654C7]">
                    <Compass className="h-5 w-5" />
                  </span>
                  <h3 className="font-serif text-lg font-bold text-[#26231E]">
                    开始规划第 {activeCh} 章滚动细纲
                  </h3>
                  <p className="mx-auto max-w-md text-xs leading-relaxed text-[#6E685F]">
                    Story Architect 将自动读取前 {priorCh} 章生效的人物槽位状态、到期伏笔线索与本章粗纲，为你拆解出结构化的分场（Scenes）与情节节拍（Beats）。
                  </p>
                  <div className="pt-2">
                    <Button size="lg" onClick={generateChapterPlanForActiveCh}>
                      <Sparkles className="h-4 w-4" />
                      调用 Architect 生成第 {activeCh} 章细纲
                    </Button>
                  </div>
                </div>
              ) : (
                <>
                  {/* Scenes Strip */}
                  <div className="rounded-2xl border border-black/[0.07] bg-white p-4 shadow-2xs space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-[#26231E]">
                        本章出场场景与角色编排（Story Day {chMeta.plan.story_day}）
                      </span>
                      <button
                        onClick={generateChapterPlanForActiveCh}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-[#5654C7] hover:underline cursor-pointer"
                      >
                        <Wand2 className="h-3 w-3" />
                        AI 重新生成细纲
                      </button>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {chMeta.plan.scenes.map((sc) => (
                        <div
                          key={sc.id}
                          className="inline-flex items-center gap-1.5 rounded-xl border border-black/[0.06] bg-[#FAF9F6] px-3 py-1.5 text-xs"
                        >
                          <MapPin className="h-3.5 w-3.5 text-[#5654C7]" />
                          <strong className="font-mono text-[#4745B3]">{sc.id}</strong>
                          <span className="font-medium text-[#26231E]">
                            {entityLabel(entities, sc.location)}
                          </span>
                          {sc.characters.length > 0 && (
                            <span className="text-[#7A746B]">
                              （{sc.characters.map((c) => entityLabel(entities, c)).join("、")}）
                            </span>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* Editable Beat Cards */}
                  <div className="space-y-3">
                    <div className="flex items-center justify-between text-xs text-[#6E685F]">
                      <span className="font-semibold text-[#26231E]">
                        分场情节节拍（可直接点击文字修改，或增删节拍）
                      </span>
                      <span>共 {chMeta.plan.beats.length} 个节拍</span>
                    </div>

                    {chMeta.plan.beats.map((beat, idx) => (
                      <div
                        key={beat.id}
                        className="group rounded-2xl border border-black/[0.07] bg-white p-4 shadow-2xs transition-all focus-within:border-[#5654C7] space-y-2"
                      >
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <span className="rounded-lg bg-[#EEF0FC] px-2 py-0.5 font-mono text-[11px] font-semibold text-[#4745B3]">
                              节拍 {idx + 1} · {beat.id} ({beat.scene})
                            </span>
                            {beat.threads?.map((th, ti) => (
                              <Badge key={ti} variant="sage" className="text-[10px]">
                                <GitBranch className="h-2.5 w-2.5" />
                                {th.thread} ({th.kind})
                              </Badge>
                            ))}
                          </div>
                          {chMeta.plan!.beats.length > 1 && (
                            <button
                              onClick={() => deleteBeatFromPlan(beat.id)}
                              title="删除此节拍"
                              className="rounded-lg p-1 text-[#9E988E] opacity-0 group-hover:opacity-100 hover:bg-[#FCEBEC] hover:text-[#98323B] transition-all cursor-pointer"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </div>

                        <textarea
                          rows={2}
                          value={beat.text}
                          readOnly={live && !gate.canApprovePlan}
                          onChange={(e) => updateBeatText(beat.id, e.target.value)}
                          className="w-full resize-none rounded-lg bg-[#FCFBF9] p-2 text-xs leading-relaxed text-[#26231E] border border-transparent focus:border-black/[0.08] focus:bg-white focus:outline-none"
                        />
                      </div>
                    ))}

                    {/* Add New Beat Row */}
                    <div className="flex gap-2">
                      <input
                        value={newBeatText}
                        onChange={(e) => setNewBeatText(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && newBeatText.trim()) {
                            addBeatToPlan(chMeta.plan!.scenes[0]?.id || "s1", newBeatText);
                            setNewBeatText("");
                          }
                        }}
                        placeholder="输入新节拍内容，补充你想加入的桥段或细节…"
                        className="flex-1 rounded-xl border border-black/[0.09] bg-white px-3.5 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
                      />
                      <Button
                        variant="outline"
                        onClick={() => {
                          addBeatToPlan(
                            chMeta.plan!.scenes[0]?.id || "s1",
                            newBeatText || "补充新的冲突推进节拍"
                          );
                          setNewBeatText("");
                        }}
                      >
                        <Plus className="h-3.5 w-3.5" />
                        新增节拍
                      </Button>
                    </div>
                  </div>

                  {/* AI Feedback Revise + Primary Approve Button */}
                  <div className="rounded-2xl border border-[#5654C7]/20 bg-white p-4 shadow-xs space-y-3">
                    <div className="flex gap-2">
                      <input
                        value={planFeedback}
                        onChange={(e) => setPlanFeedback(e.target.value)}
                        placeholder="或输入自然语言改纲想法（如：在末尾增加一段暗处有人窥视的悬念）交 Architect 重拟…"
                        className="flex-1 rounded-xl border border-black/[0.09] bg-[#FAF9F6] px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
                      />
                      <Button
                        variant="secondary"
                        onClick={() => {
                          reviseBeatSheet(planFeedback);
                          setPlanFeedback("");
                        }}
                      >
                        <Send className="h-3.5 w-3.5" />
                        AI 重拟细纲
                      </Button>
                    </div>

                    <Button size="lg" className="w-full" onClick={approveBeatSheetAndDraft}>
                      <CheckCircle2 className="h-4 w-4" />
                      批准第 {activeCh} 章细纲 → 进入第 2 步：写稿工作台
                      <ArrowRight className="h-4 w-4" />
                    </Button>
                  </div>
                </>
              )}
            </div>
          )}

          {/* =====================================================================
              STAGE 4: CANON WRITE-BACK WORKBENCH (`pipelineStage === "canon"` & !isChFinal)
             ===================================================================== */}
          {canonPending && (
            <div onClick={(e) => e.stopPropagation()} className="space-y-5 pb-24">
              <div className="rounded-3xl border border-black/[0.08] bg-white p-6 shadow-xs space-y-4">
                <div className="flex items-start justify-between gap-2 border-b border-black/[0.06] pb-3.5">
                  <div>
                    <Badge variant="sage">第 4 步 · 定稿记忆抽取与回灌核准</Badge>
                    <h3 className="mt-1.5 font-serif text-lg font-bold text-[#26231E]">
                      确认写入《Knowledge 时态设定库》的本章增量
                    </h3>
                    <p className="mt-0.5 text-xs text-[#6E685F]">
                      仅定稿正文参与时态重放；勾选确认后，第 {activeCh} 章状态即刻生效供第 {activeCh + 1} 章调用。
                    </p>
                  </div>
                  <button
                    onClick={() => setAllCanonChecks(checkedCanonCount < totalCanonCheckable)}
                    className="shrink-0 text-xs font-medium text-[#5654C7] hover:underline cursor-pointer"
                  >
                    {checkedCanonCount < totalCanonCheckable ? "全选全部条目" : "取消全选"}
                  </button>
                </div>

                {activeExtraction?.summary && (
                  <div className="rounded-xl bg-[#FAF9F6] p-3 text-xs text-[#4A453E] border border-black/[0.05]">
                    <strong className="text-[#26231E]">自动生成的本章摘要（供后续近章回顾与卷宗浓缩）：</strong>
                    <p className="mt-1 leading-relaxed">{activeExtraction.summary}</p>
                  </div>
                )}

                {activeExtraction && (
                  <div className="space-y-3">
                    <div className="text-xs font-semibold text-[#3B3730]">
                      封闭槽位状态变更（{activeExtraction.deltas.length} 条）与伏笔推进（{activeExtraction.threads.length} 条）
                    </div>
                    <div className="max-h-80 space-y-2 overflow-y-auto pr-1">
                      {activeExtraction.deltas.map((d, idx) => {
                        const key = `delta-${idx}`;
                        return (
                          <div
                            key={key}
                            className="flex items-start gap-2.5 rounded-xl border border-[#225B3A]/18 bg-[#E6F2EA]/35 p-3 text-xs"
                          >
                            <Checkbox
                              checked={Boolean(canonCheckedKeys[key])}
                              onCheckedChange={() => toggleCanonCheck(key)}
                            />
                            <div className="flex-1 space-y-0.5">
                              <div className="flex items-center justify-between">
                                <span className="font-semibold text-[#26231E]">
                                  {entityLabel(entities, d.entity)} ·{" "}
                                  {d.key ? `${d.slot}[${d.key}]` : d.slot}
                                </span>
                                <Badge variant={d.op === "set" ? "sage" : "rose"} className="text-[10px] py-0">
                                  {d.op.toUpperCase()}
                                </Badge>
                              </div>
                              {d.value && <div className="text-[#3B3730]">{d.value}</div>}
                              <div className="text-[11px] text-[#6E685F] italic">
                                原句引文：「{d.quote}」 {d.pid ? `[${d.pid}]` : ""}
                              </div>
                              {!canonCheckedKeys[key] && (
                                <CanonRejectReasonSelect
                                  value={canonRejectReasons[key]}
                                  onChange={(v) => setCanonRejectReason(key, v)}
                                />
                              )}
                            </div>
                          </div>
                        );
                      })}

                      {activeExtraction.threads.map((t, idx) => {
                        const key = `thread-${idx}`;
                        return (
                          <div
                            key={key}
                            className="flex items-start gap-2.5 rounded-xl border border-black/[0.06] bg-[#FCFBF9] p-3 text-xs"
                          >
                            <Checkbox
                              checked={Boolean(canonCheckedKeys[key])}
                              onCheckedChange={() => toggleCanonCheck(key)}
                            />
                            <div className="flex-1">
                              <div className="flex items-center justify-between">
                                <span className="font-mono font-semibold text-[#4745B3]">
                                  伏笔 {t.thread}
                                </span>
                                <Badge variant="default" className="text-[10px] py-0">
                                  {t.kind}
                                </Badge>
                              </div>
                              <div className="mt-0.5 text-[11px] text-[#6E685F] italic">
                                「{t.quote}」
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>

                    {activeExtraction.rejected.length > 0 && (
                      <div className="rounded-xl bg-[#F5F3EE] px-3 py-2 font-mono text-[11px] text-[#7A746B] flex items-center gap-2">
                        <ShieldX className="h-3.5 w-3.5 text-[#98323B] shrink-0" />
                        <span>
                          D9 代码防幻觉护栏已自动拦截 {activeExtraction.rejected.length} 条非原文引句/未登记实体项
                        </span>
                      </div>
                    )}
                  </div>
                )}

                <Button size="lg" className="w-full" onClick={commitCanonWriteback}>
                  <DatabaseZap className="h-4 w-4" />
                  确认回灌勾选的 {checkedCanonCount} 项至设定库，完成第 {activeCh} 章定稿
                </Button>
                {afterCanon && (
                  <p className="text-center text-[11px] text-[#7A746B]">提交后{afterCanon}（可在顶栏切换写作模式）</p>
                )}
              </div>
            </div>
          )}

          {/* =====================================================================
              STAGE 2 EMPTY LAUNCHPAD: AI DRAFT VS MANUAL WRITE (`pipelineStage === "draft"` & 0 paras)
             ===================================================================== */}
          {pipelineStage === "draft" && workingParagraphs.length === 0 && (
            <div onClick={(e) => e.stopPropagation()} className="space-y-5 pb-24">
              {chMeta?.plan && (
                <div className="rounded-2xl border border-black/[0.06] bg-white p-4 space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[#26231E]">已锁定的本章细纲节拍参考：</span>
                    <button
                      onClick={() => setPipelineStage("plan")}
                      className="text-[11px] text-[#5654C7] hover:underline cursor-pointer"
                    >
                      返回调整细纲
                    </button>
                  </div>
                  <div className="space-y-1 text-xs text-[#5C574F]">
                    {chMeta.plan.beats.map((b, i) => (
                      <div key={b.id}>
                        <strong className="font-mono text-[#5654C7] mr-1.5">b{i + 1}.</strong>
                        {b.text}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div
                  onClick={generateDraftByAI}
                  className="group flex flex-col justify-between rounded-3xl border border-[#5654C7]/30 bg-white p-6 shadow-xs transition-all hover:border-[#5654C7] hover:shadow-md cursor-pointer space-y-4"
                >
                  <div className="space-y-2">
                    <span className="inline-flex h-10 w-10 items-center justify-center rounded-2xl bg-[#EEF0FC] text-[#5654C7]">
                      <Sparkles className="h-5 w-5" />
                    </span>
                    <h3 className="font-serif text-base font-bold text-[#26231E]">
                      AI Writer 按细纲执笔初稿
                    </h3>
                    <p className="text-xs leading-relaxed text-[#6E685F]">
                      自动组装 10,000 字预算 Context Pack（本章细纲 + 登场实体时态状态 + 文风口吻锚点 + 上章末尾衔接），一键生成分段正文初稿。
                    </p>
                  </div>
                  <Button className="w-full">
                    <Wand2 className="h-3.5 w-3.5" />
                    立即生成本章初稿
                  </Button>
                </div>

                <div
                  onClick={() => {
                    startManualDraft();
                    if (!live) setEditingPid(`p${String(activeCh).padStart(3, "0")}-001`);
                  }}
                  title={live ? "Live 模式暂不支持从空白手写起稿，可以先 AI 起稿再改" : undefined}
                  className={cn(
                    "group flex flex-col justify-between rounded-3xl border border-black/[0.08] bg-white p-6 shadow-xs transition-all space-y-4",
                    live ? "opacity-50 cursor-not-allowed" : "hover:border-black/[0.2] hover:shadow-md cursor-pointer"
                  )}
                >
                  <div className="space-y-2">
                    <span className="inline-flex h-10 w-10 items-center justify-center rounded-2xl bg-[#F2EFE9] text-[#3B3730]">
                      <BookOpen className="h-5 w-5" />
                    </span>
                    <h3 className="font-serif text-base font-bold text-[#26231E]">
                      作者亲自执笔手写
                    </h3>
                    <p className="text-xs leading-relaxed text-[#6E685F]">
                      直接在 68ch 微暖纸张画布从第一段开始创作，随时输入 <code className="font-mono">@</code> 检索设定库实时状态，写完再交审校流水线核查一致性。
                    </p>
                  </div>
                  <Button variant="outline" className="w-full">
                    <PenLine className="h-3.5 w-3.5" />
                    创建首段开始手写
                  </Button>
                </div>
              </div>
            </div>
          )}

          {/* =====================================================================
              MANUSCRIPT PROSE & INLINE DIFF CANVAS (SHOWN IN DRAFT / REVIEW / FINALIZED)
             ===================================================================== */}
          {pipelineStage !== "plan" &&
            !canonPending &&
            workingParagraphs.length > 0 && (
              <>
                {manuscriptMode === "diff" ? (
                  <div className="space-y-5 pb-24">
                    <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-black/[0.07] bg-white px-4 py-2.5 shadow-2xs">
                      <div className="flex items-center gap-2 text-xs text-[#4A453E]">
                        <GitCompare className="h-4 w-4 text-[#5654C7]" />
                        {pendingHunkCount > 0 ? (
                          <span>
                            检出 <strong className="text-[#26231E]">{pendingHunkCount}</strong> 处分句级修订建议：
                            <span className="ml-1.5 rounded bg-[#E6F2EA] px-1.5 py-0.5 text-[11px] text-[#225B3A]">
                              鼠尾草绿新增
                            </span>
                            <span className="ml-1 rounded bg-[#FCEBEC] px-1.5 py-0.5 text-[11px] text-[#98323B] line-through">
                              淡玫瑰红删除
                            </span>
                          </span>
                        ) : (
                          <span className="text-[#225B3A] font-medium">
                            所有分句 Diff 均已处理完毕，可点击下方按钮进入状态回灌
                          </span>
                        )}
                      </div>

                      {pendingHunkCount > 0 && (
                        <div className="flex items-center gap-1.5">
                          <Button
                            variant="sage"
                            size="xs"
                            onClick={() => resolveAllDiffHunks("accept")}
                          >
                            <Check className="h-3 w-3" />
                            全部接受 ({pendingHunkCount})
                          </Button>
                          <Button
                            variant="rose"
                            size="xs"
                            onClick={() => resolveAllDiffHunks("reject")}
                          >
                            <X className="h-3 w-3" />
                            全部还原
                          </Button>
                        </div>
                      )}
                    </div>

                    {diffRows
                      .filter((row) => !onlyChangedDiff || row.op !== "same")
                      .map((row, idx, arr) => {
                        const prevScene = idx > 0 ? arr[idx - 1].scene : null;
                        const showSceneHeader = row.scene && row.scene !== prevScene;
                        const sceneInfo = row.scene ? sceneMetaById.get(row.scene) : null;
                        const linkedIssues = issuesByPid.get(row.pid) || [];
                        const isHighlighted = highlightedPid === row.pid;

                        return (
                          <React.Fragment key={row.pid}>
                            {showSceneHeader && (
                              <div className="my-6 flex items-center gap-2 text-[11px] text-[#8E887E] select-none">
                                <span className="inline-flex items-center gap-1 rounded-full border border-black/[0.06] bg-[#F5F3EE] px-2.5 py-0.5 font-sans">
                                  <MapPin className="h-3 w-3 text-[#5654C7]" />
                                  <span>
                                    场景 {row.scene} · {sceneInfo?.locationName || row.scene}
                                  </span>
                                  {sceneInfo?.charNames.length ? (
                                    <span className="text-[#9E988E]">
                                      （在场：{sceneInfo.charNames.join("、")}）
                                    </span>
                                  ) : null}
                                </span>
                                <div className="h-px flex-1 bg-black/[0.05]" />
                              </div>
                            )}

                            <div
                              ref={(el) => {
                                paraRefs.current[row.pid] = el;
                              }}
                              className={cn(
                                "group relative rounded-xl px-3.5 py-2.5 transition-all",
                                row.op !== "same" && "bg-white/90 border border-black/[0.06] shadow-2xs",
                                isHighlighted && "pid-linked-active ring-1 ring-[#5654C7]/35"
                              )}
                            >
                              <div className="mb-1 flex items-center justify-between text-[10.5px] font-mono text-[#9E988E] select-none">
                                <div className="flex items-center gap-2">
                                  <span>[{row.pid}]</span>
                                  {row.op !== "same" && (
                                    <span className="rounded bg-[#EEF0FC] px-1.5 py-0 text-[10px] text-[#4745B3]">
                                      {row.op === "added"
                                        ? "新增段"
                                        : row.op === "removed"
                                        ? "删除段"
                                        : "段落修订"}
                                    </span>
                                  )}
                                </div>

                                {linkedIssues.length > 0 && (
                                  <div className="flex items-center gap-1">
                                    {linkedIssues.map((iss) => (
                                      <button
                                        key={iss.id}
                                        onClick={(e) => {
                                          e.stopPropagation();
                                          jumpToParagraphAndIssue(row.pid, iss.id);
                                        }}
                                        className="inline-flex items-center gap-1 rounded-full bg-[#FEF5E7] px-2 py-0.5 text-[10px] font-sans font-medium text-[#9A5B13] border border-[#9A5B13]/20 hover:bg-[#FDE9C9] cursor-pointer"
                                      >
                                        <AlertTriangle className="h-2.5 w-2.5" />
                                        <span>#{iss.id} 关联冲突</span>
                                      </button>
                                    ))}
                                  </div>
                                )}
                              </div>

                              <div className="literary-prose">
                                {row.tokens.map((tok) => {
                                  if (tok.kind === "equal") {
                                    return <span key={tok.id}>{tok.newText}</span>;
                                  }
                                  return (
                                    <span
                                      key={tok.id}
                                      className="mx-0.5 inline rounded-md border border-black/[0.06] bg-[#FAF9F6] px-1 py-0.5 align-baseline"
                                    >
                                      {tok.oldText && (
                                        <del className="rounded-xs bg-[#FCEBEC] px-1 text-[#98323B] decoration-[#98323B]/65 line-through">
                                          {tok.oldText}
                                        </del>
                                      )}
                                      {tok.newText && (
                                        <ins className="ml-0.5 rounded-xs bg-[#E6F2EA] px-1 text-[#225B3A] no-underline">
                                          {tok.newText}
                                        </ins>
                                      )}
                                      <span className="ml-1 inline-flex items-center gap-0.5 align-middle font-sans">
                                        <button
                                          onClick={(e) => {
                                            e.stopPropagation();
                                            resolveDiffHunk(tok.id, "accept");
                                          }}
                                          title="接受此处改写"
                                          className="inline-flex items-center gap-0.5 rounded bg-[#225B3A] px-1.5 py-0.5 text-[10px] font-medium text-white hover:bg-[#1B492E] cursor-pointer"
                                        >
                                          <Check className="h-2.5 w-2.5" />
                                          接受
                                        </button>
                                        <button
                                          onClick={(e) => {
                                            e.stopPropagation();
                                            resolveDiffHunk(tok.id, "reject");
                                          }}
                                          title="拒绝并保留原句"
                                          className="inline-flex items-center gap-0.5 rounded bg-white px-1.5 py-0.5 text-[10px] font-medium text-[#98323B] border border-[#98323B]/25 hover:bg-[#FCEBEC] cursor-pointer"
                                        >
                                          <X className="h-2.5 w-2.5" />
                                          拒绝
                                        </button>
                                      </span>
                                    </span>
                                  );
                                })}
                              </div>
                            </div>
                          </React.Fragment>
                        );
                      })}

                    {pipelineStage === "review" && (
                      <div className="pt-4">
                        <Button size="lg" className="w-full" onClick={submitReviewAndAdvance}>
                          <CheckCircle2 className="h-4 w-4" />
                          完成本章审校 → 进入第 4 步：定稿状态回灌
                          <ArrowRight className="h-4 w-4" />
                        </Button>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="space-y-4 pb-28">
                    <div className="mb-2 flex items-center justify-between text-[11px] text-[#8E887E] select-none">
                      <span className="inline-flex items-center gap-1">
                        <AtSign className="h-3 w-3 text-[#5654C7]" />
                        <span>
                          点击任意段落原地编辑，输入{" "}
                          <kbd className="rounded bg-[#EFECE5] px-1 font-mono text-[10px]">@</kbd>{" "}
                          唤出设定库实时引用，Enter 拆段
                        </span>
                      </span>
                    </div>

                    {workingParagraphs.map((para, idx) => {
                      const prevScene = idx > 0 ? workingParagraphs[idx - 1].scene : null;
                      const showSceneHeader = para.scene && para.scene !== prevScene;
                      const sceneInfo = para.scene ? sceneMetaById.get(para.scene) : null;
                      const linkedIssues = issuesByPid.get(para.pid) || [];
                      const isEditing = editingPid === para.pid;
                      const isHighlighted = highlightedPid === para.pid;

                      return (
                        <React.Fragment key={para.pid}>
                          {showSceneHeader && (
                            <div className="my-6 flex items-center gap-2 text-[11px] text-[#8E887E] select-none">
                              <span className="inline-flex items-center gap-1 rounded-full border border-black/[0.06] bg-[#F5F3EE] px-2.5 py-0.5 font-sans">
                                <MapPin className="h-3 w-3 text-[#5654C7]" />
                                <span>
                                  场景 {para.scene} · {sceneInfo?.locationName || para.scene}
                                </span>
                                {sceneInfo?.charNames.length ? (
                                  <span className="text-[#9E988E]">
                                    （在场：{sceneInfo.charNames.join("、")}）
                                  </span>
                                ) : null}
                              </span>
                              <div className="h-px flex-1 bg-black/[0.05]" />
                            </div>
                          )}

                          <div
                            ref={(el) => {
                              paraRefs.current[para.pid] = el;
                            }}
                            onClick={(e) => {
                              e.stopPropagation();
                              setEditingPid(para.pid);
                            }}
                            className={cn(
                              "group relative rounded-xl px-3 py-2 transition-all",
                              isEditing
                                ? "bg-white ring-1 ring-[#5654C7]/35 shadow-[0_2px_12px_rgba(86,84,199,0.06)]"
                                : "hover:bg-black/[0.018]",
                              linkedIssues.length > 0 && !isEditing && "border-l-2 border-l-[#D97706]/65 pl-3.5",
                              isHighlighted && "pid-linked-active ring-1 ring-[#5654C7]/35"
                            )}
                          >
                            <div className="mb-0.5 flex items-center justify-between text-[10px] font-mono text-[#B0A99E] opacity-75 group-hover:opacity-100 select-none">
                              <span>{para.pid}</span>

                              <div className="flex items-center gap-1.5 font-sans">
                                {isEditing && !live && (
                                  <>
                                    <button
                                      type="button"
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        aiPolishParagraph(para.pid, "expand");
                                      }}
                                      className="inline-flex items-center gap-1 rounded-md bg-[#EEF0FC] px-2 py-0.5 text-[10px] font-medium text-[#4745B3] hover:bg-[#E0E4FA] cursor-pointer"
                                    >
                                      <Wand2 className="h-2.5 w-2.5" />
                                      AI 扩写细节
                                    </button>
                                    <button
                                      type="button"
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        aiPolishParagraph(para.pid, "tighten");
                                      }}
                                      className="inline-flex items-center gap-1 rounded-md bg-[#F2EFE9] px-2 py-0.5 text-[10px] font-medium text-[#4A453E] hover:bg-[#E5E0D6] cursor-pointer"
                                    >
                                      精简句式
                                    </button>
                                  </>
                                )}
                                {linkedIssues.map((iss) => (
                                  <button
                                    key={iss.id}
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      jumpToParagraphAndIssue(para.pid, iss.id);
                                    }}
                                    className="inline-flex items-center gap-1 rounded-full bg-[#FEF5E7] px-2 py-0.5 text-[10px] font-medium text-[#9A5B13] border border-[#9A5B13]/20 hover:bg-[#FDE9C9] cursor-pointer"
                                  >
                                    <AlertTriangle className="h-2.5 w-2.5" />
                                    <span>
                                      #{iss.id} {iss.severity === "high" ? "高危冲突" : "审校待决"}
                                    </span>
                                  </button>
                                ))}
                              </div>
                            </div>

                            {isEditing ? (
                              <div className="relative">
                                <textarea
                                  ref={textareaRef}
                                  autoFocus
                                  placeholder="在此输入本章正文内容，输入 @ 可随时唤出人物/地点/器物实时状态…"
                                  value={para.text}
                                  onClick={(e) => e.stopPropagation()}
                                  onChange={(e) => {
                                    const val = e.target.value;
                                    const caret = e.target.selectionStart ?? val.length;
                                    updateParagraphText(para.pid, val);

                                    const uptoCaret = val.slice(0, caret);
                                    const atMatch = uptoCaret.match(/@([^\s，。！？；：“”@]{0,14})$/);
                                    if (atMatch && atMatch.index !== undefined) {
                                      setMentionState({
                                        pid: para.pid,
                                        atIndex: atMatch.index,
                                        query: atMatch[1],
                                        selectedIdx: 0,
                                      });
                                    } else {
                                      setMentionState(null);
                                    }
                                  }}
                                  onKeyDown={(e) => {
                                    if (mentionState && mentionCandidates.length > 0) {
                                      if (e.key === "ArrowDown") {
                                        e.preventDefault();
                                        setMentionState((s) =>
                                          s
                                            ? {
                                                ...s,
                                                selectedIdx: (s.selectedIdx + 1) % mentionCandidates.length,
                                              }
                                            : null
                                        );
                                        return;
                                      }
                                      if (e.key === "ArrowUp") {
                                        e.preventDefault();
                                        setMentionState((s) =>
                                          s
                                            ? {
                                                ...s,
                                                selectedIdx:
                                                  (s.selectedIdx - 1 + mentionCandidates.length) %
                                                  mentionCandidates.length,
                                              }
                                            : null
                                        );
                                        return;
                                      }
                                      if (e.key === "Enter" || e.key === "Tab") {
                                        e.preventDefault();
                                        const picked =
                                          mentionCandidates[mentionState.selectedIdx] || mentionCandidates[0];
                                        if (picked) insertMentionEntity(picked);
                                        return;
                                      }
                                      if (e.key === "Escape") {
                                        setMentionState(null);
                                        return;
                                      }
                                    }

                                    if (e.key === "Enter" && !e.shiftKey && !mentionState) {
                                      e.preventDefault();
                                      const caret = e.currentTarget.selectionStart ?? para.text.length;
                                      const before = para.text.slice(0, caret).trim();
                                      const after = para.text.slice(caret).trim();
                                      if (before && after) {
                                        const newPid = splitParagraphAfter(para.pid, before, after);
                                        setEditingPid(newPid);
                                      } else {
                                        const newPid = addNewParagraph();
                                        setEditingPid(newPid);
                                      }
                                    }
                                  }}
                                  className="literary-prose w-full resize-none bg-transparent focus:outline-none"
                                />

                                {mentionState && mentionState.pid === para.pid && (
                                  <div
                                    onClick={(e) => e.stopPropagation()}
                                    className="z-40 mt-2 w-full max-w-md overflow-hidden rounded-2xl border border-[#5654C7]/25 bg-white shadow-[0_12px_36px_rgba(38,35,30,0.14)]"
                                  >
                                    <div className="flex items-center justify-between border-b border-black/[0.06] bg-[#FAF9F6] px-3 py-1.5 text-[11px] text-[#6E685F]">
                                      <span className="inline-flex items-center gap-1 font-medium text-[#4745B3]">
                                        <AtSign className="h-3 w-3" />
                                        引用 Canon 设定（第 {priorCh} 章末生效状态）
                                      </span>
                                      <span className="font-mono text-[10px]">↑↓ 选择 · Enter 插入</span>
                                    </div>

                                    {mentionCandidates.length === 0 ? (
                                      <div className="px-3 py-3 text-xs text-[#8E887E]">
                                        未找到匹配「{mentionState.query}」的登记实体
                                      </div>
                                    ) : (
                                      <div className="max-h-64 overflow-y-auto p-1">
                                        {mentionCandidates.map((ent, mIdx) => {
                                          const entFacts = getStateAfter(facts, priorCh, ent.id);
                                          const brief = entFacts
                                            .slice(0, 2)
                                            .map(
                                              (f) =>
                                                `${f.slot}:${
                                                  f.slot === "位置"
                                                    ? entityLabel(entities, f.value)
                                                    : f.value.slice(0, 16)
                                                }`
                                            )
                                            .join(" · ");

                                          return (
                                            <button
                                              key={ent.id}
                                              onClick={() => insertMentionEntity(ent)}
                                              className={cn(
                                                "flex w-full flex-col items-start gap-0.5 rounded-xl px-3 py-2 text-left transition-colors cursor-pointer",
                                                mIdx === mentionState.selectedIdx
                                                  ? "bg-[#EEF0FC] text-[#26231E]"
                                                  : "hover:bg-[#F7F6F3]"
                                              )}
                                            >
                                              <div className="flex w-full items-center justify-between">
                                                <span className="font-serif text-xs font-semibold text-[#26231E]">
                                                  {ent.name}
                                                  <span className="ml-1.5 font-mono text-[10.5px] font-normal text-[#8E887E]">
                                                    {ent.id}
                                                  </span>
                                                </span>
                                                <Badge variant="neutral" className="text-[10px] py-0">
                                                  {ent.kind}
                                                </Badge>
                                              </div>
                                              <span className="truncate w-full text-[11px] text-[#6E685F]">
                                                {brief || (ent.aliases.length ? `别名：${ent.aliases.join("、")}` : "已登记核心设定")}
                                              </span>
                                            </button>
                                          );
                                        })}
                                      </div>
                                    )}
                                  </div>
                                )}
                              </div>
                            ) : (
                              <p className="literary-prose indent-8">
                                <AnnotatedProseText
                                  text={para.text}
                                  entities={entities}
                                  onSelectEntity={(ent) => {
                                    pinEntity(ent.id);
                                    setRightTab("context");
                                    showToast(`已将「${ent.name}」钉入右侧「上下文 @」速查卡`);
                                  }}
                                />
                              </p>
                            )}
                          </div>
                        </React.Fragment>
                      );
                    })}

                    {/* End-of-Chapter Controls: Add Paragraph & Stage Progression */}
                    {!isChFinal && (
                      <div
                        onClick={(e) => e.stopPropagation()}
                        className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-black/[0.06] pt-5"
                      >
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => {
                            const pid = addNewParagraph();
                            setEditingPid(pid);
                          }}
                        >
                          <Plus className="h-3.5 w-3.5" />
                          继续新增下一段
                        </Button>

                        {pipelineStage === "draft" && (
                          <Button onClick={runCheckFromDraft}>
                            初稿完成 → 进入第 3 步：一致性审校
                            <ArrowRight className="h-3.5 w-3.5" />
                          </Button>
                        )}

                        {pipelineStage === "review" && (
                          <Button onClick={submitReviewAndAdvance}>
                            审校通过 → 进入第 4 步：定稿状态回灌
                            <ArrowRight className="h-3.5 w-3.5" />
                          </Button>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </>
            )}
        </div>
      </div>
    </div>
  );
}
