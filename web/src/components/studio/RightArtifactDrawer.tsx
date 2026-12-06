"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Compass,
  ShieldAlert,
  DatabaseZap,
  AtSign,
  Bot,
  MessageSquarePlus,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Quote,
  Scale,
  Send,
  Sparkles,
  X,
  Plus,
  Layers,
  GitBranch,
  ShieldX,
  ExternalLink,
  Play,
} from "lucide-react";
import { canonCommitHint, currentLiveGate, useStudioStore } from "@/store/useStudioStore";
import { entityLabel, getStateBefore } from "@/lib/canonEngine";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Checkbox,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/ui/primitives";
import { TelemetryBar } from "./TelemetryBar";
import { CanonRejectReasonSelect } from "./CanonRejectReason";
import { PipelineStage, RightDrawerTab, RulingKind } from "@/types/studio";
import { cn } from "@/lib/utils";

const RULING_OPTIONS: Array<{ id: RulingKind; label: string; desc: string }> = [
  {
    id: "resolved_implicitly",
    label: "前文隐式已解决",
    desc: "自动在前一章补写 op=end 结束增量，不再重复报警",
  },
  {
    id: "intentional",
    label: "有意留白 / 伏笔",
    desc: "作为新线索登记进 threads 表，交后续章节回收",
  },
  {
    id: "detector_error",
    label: "检测器误报",
    desc: "记入误报评测集并在本章抑制同类候选",
  },
  {
    id: "accept",
    label: "仅单条放行",
    desc: "接受现状放行本条，不改动 Canon 事实表",
  },
];

const QUICK_ROUTER_PROMPTS = [
  "查沈砚在第5章末的状态",
  "后续章节文风融合东野圭吾的冷克制感",
  "把第4章洛七左腕烙印改为右腕",
  "调整第7章起乌骨集粗纲节奏",
  "重写第5章结尾段加重悬念",
];

export function RightArtifactDrawer() {
  const {
    rightTab,
    setRightTab,
    pipelineStage,
    setPipelineStage,
    activeCh,
    chapters,
    entities,
    facts,
    activeIssues,
    issueChoices,
    setIssueChoice,
    applyIssueRuling,
    reproposeIssuePlan,
    submitReviewAndAdvance,
    focusedIssueId,
    jumpToParagraphAndIssue,
    beatAnnotations,
    setBeatAnnotation,
    reviseBeatSheet,
    approveBeatSheetAndDraft,
    activeExtraction,
    canonCheckedKeys,
    toggleCanonCheck,
    canonRejectReasons,
    setCanonRejectReason,
    setAllCanonChecks,
    commitCanonWriteback,
    canonCommittedChs,
    pinnedEntityIds,
    pinEntity,
    unpinEntity,
    activeContextPack,
    copilotMessages,
    sendCopilotCommand,
    confirmRouterTask,
    cancelRouterTask,
    setImpactChapterDecision,
    executeImpactSweep,
    setCenterView,
    startNextChapter,
    chapterSeq,
  } = useStudioStore();
  // Live：回灌核准后推进器会跑到哪（按当前写作模式的策略表）
  const afterCanon = useStudioStore((s) => canonCommitHint(s));
  // ④ Live：细纲卡的重拟 / 批准只在状态机停在这一章的细纲审批点时出现（选布尔值，避免 selector 每次返回新对象）
  // Live：一部写完（DONE）时没有「下一章」可开，引导去连载管理新开一部
  const liveBookDone = useStudioStore((s) => s.dataSourceMode === "live" && s.liveSnapshot?.machine.state === "DONE");
  const liveCanApprovePlan = useStudioStore((s) => (s.dataSourceMode === "live" ? currentLiveGate(s).canApprovePlan : null));

  // Allow switching which Artifact card family is inspected inside Tab 1, synced with pipelineStage
  const [artifactCardView, setArtifactCardView] = useState<"beat" | "review" | "canon">("review");
  const [annotatingBeatId, setAnnotatingBeatId] = useState<string | null>(null);
  const [beatFeedback, setBeatFeedback] = useState("");
  const [reproposeOpenId, setReproposeOpenId] = useState<number | null>(null);
  const [reproposeText, setReproposeText] = useState("");
  const [droppedOpen, setDroppedOpen] = useState(false);
  const [rejectedOpen, setRejectedOpen] = useState(false);
  const [pinSearch, setPinSearch] = useState("");
  const [copilotInput, setCopilotInput] = useState("");

  const issueCardRefs = useRef<Record<number, HTMLDivElement | null>>({});
  const chatBottomRef = useRef<HTMLDivElement | null>(null);

  // Sync sub-view automatically when pipelineStage changes
  useEffect(() => {
    const map: Record<PipelineStage, "beat" | "review" | "canon"> = {
      plan: "beat",
      draft: "beat",
      review: "review",
      canon: "canon",
    };
    setArtifactCardView(map[pipelineStage]);
  }, [pipelineStage]);

  // Scroll to focused ReviewIssue card when clicked from manuscript gutter
  useEffect(() => {
    if (focusedIssueId && issueCardRefs.current[focusedIssueId]) {
      setArtifactCardView("review");
      issueCardRefs.current[focusedIssueId]?.scrollIntoView({
        behavior: "smooth",
        block: "nearest",
      });
    }
  }, [focusedIssueId]);

  useEffect(() => {
    if (rightTab === "copilot") {
      chatBottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [copilotMessages, rightTab]);

  const chMeta = chapters.find((c) => c.ch === activeCh);

  const openBlockingIssues = useMemo(
    () =>
      activeIssues.filter(
        (i) => i.status === "open" && i.action !== "drop" && i.action !== "none"
      ),
    [activeIssues]
  );

  const nonBlockingOrDropped = useMemo(
    () =>
      activeIssues.filter(
        (i) => i.status !== "open" || i.action === "drop" || i.action === "none"
      ),
    [activeIssues]
  );

  const checkedCanonCount = useMemo(
    () => Object.values(canonCheckedKeys).filter(Boolean).length,
    [canonCheckedKeys]
  );
  const totalCanonCheckable = Object.keys(canonCheckedKeys).length;

  const isChCommitted = canonCommittedChs.includes(activeCh);

  const unpinnedSearchMatches = useMemo(() => {
    if (!pinSearch.trim()) return [];
    const q = pinSearch.trim().toLowerCase();
    return entities
      .filter(
        (e) =>
          !pinnedEntityIds.includes(e.id) &&
          (e.name.toLowerCase().includes(q) ||
            e.id.toLowerCase().includes(q) ||
            e.aliases.some((a) => a.toLowerCase().includes(q)))
      )
      .slice(0, 6);
  }, [entities, pinnedEntityIds, pinSearch]);

  return (
    <aside className="flex h-full flex-col bg-[#F7F6F3] px-2.5 py-2 select-none overflow-hidden">
      <Tabs
        value={rightTab}
        onValueChange={(v) => setRightTab(v as RightDrawerTab)}
        className="flex h-full flex-col overflow-hidden"
      >
        {/* Top 3 Lightweight Tabs */}
        <div className="shrink-0 pb-2">
          <TabsList className="grid w-full grid-cols-3">
            <TabsTrigger value="artifacts">
              <ShieldAlert className="h-3.5 w-3.5 text-[#5654C7]" />
              <span>Artifact 审批</span>
              {openBlockingIssues.length > 0 && (
                <span className="ml-0.5 rounded-full bg-[#FEF5E7] px-1.5 text-[10px] font-semibold text-[#9A5B13]">
                  {openBlockingIssues.length}
                </span>
              )}
            </TabsTrigger>
            <TabsTrigger value="context">
              <AtSign className="h-3.5 w-3.5 text-[#5654C7]" />
              <span>上下文 @</span>
              <span className="font-mono text-[10px] opacity-70">{pinnedEntityIds.length}</span>
            </TabsTrigger>
            <TabsTrigger value="copilot">
              <Bot className="h-3.5 w-3.5 text-[#5654C7]" />
              <span>副驾对话</span>
            </TabsTrigger>
          </TabsList>
        </div>

        {/* ==================== TAB 1: ARTIFACT APPROVAL CARDS ==================== */}
        <TabsContent value="artifacts" className="flex flex-1 flex-col overflow-hidden">
          {/* Sub-switcher between the 3 core Artifact Card Types */}
          <div className="mb-2 flex items-center justify-between gap-1 whitespace-nowrap rounded-xl border border-black/[0.06] bg-white px-1.5 py-1">
            <button
              onClick={() => setArtifactCardView("beat")}
              className={cn(
                "flex-1 inline-flex items-center justify-center gap-1 whitespace-nowrap rounded-lg py-1 text-[11.5px] font-medium transition-colors cursor-pointer",
                artifactCardView === "beat"
                  ? "bg-[#EEF0FC] text-[#353399]"
                  : "text-[#6E685F] hover:bg-[#F7F6F3]"
              )}
            >
              <Compass className="h-3 w-3 shrink-0" />
              <span>细纲卡</span>
            </button>
            <button
              onClick={() => setArtifactCardView("review")}
              className={cn(
                "flex-1 inline-flex items-center justify-center gap-1 whitespace-nowrap rounded-lg py-1 text-[11.5px] font-medium transition-colors cursor-pointer",
                artifactCardView === "review"
                  ? "bg-[#EEF0FC] text-[#353399]"
                  : "text-[#6E685F] hover:bg-[#F7F6F3]"
              )}
            >
              <ShieldAlert className="h-3 w-3 shrink-0" />
              <span>审校卡</span>
              {openBlockingIssues.length > 0 && (
                <span className="font-mono text-[10px] text-[#D97706]">
                  ({openBlockingIssues.length})
                </span>
              )}
            </button>
            <button
              onClick={() => setArtifactCardView("canon")}
              className={cn(
                "flex-1 inline-flex items-center justify-center gap-1 whitespace-nowrap rounded-lg py-1 text-[11.5px] font-medium transition-colors cursor-pointer",
                artifactCardView === "canon"
                  ? "bg-[#EEF0FC] text-[#353399]"
                  : "text-[#6E685F] hover:bg-[#F7F6F3]"
              )}
            >
              <DatabaseZap className="h-3 w-3 shrink-0" />
              <span>回灌卡</span>
            </button>
          </div>

          {/* Scrollable Card Stack */}
          <div className="flex-1 space-y-2.5 overflow-y-auto pr-0.5 pb-4">
            {/* ---------- 1. BeatSheet 细纲卡 ---------- */}
            {artifactCardView === "beat" && (
              <div className="space-y-2.5">
                <div className="rounded-2xl border border-black/[0.07] bg-white p-3.5 shadow-[0_2px_8px_rgba(38,35,30,0.03)] space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-1.5">
                        <Badge variant="default">BeatSheet 细纲卡</Badge>
                        <span className="font-mono text-[10.5px] text-[#8E887E]">
                          Day {chMeta?.plan?.story_day ?? activeCh}
                        </span>
                      </div>
                      <h3 className="mt-1 font-serif text-sm font-semibold text-[#26231E]">
                        第 {activeCh} 章《{chMeta?.title}》滚动细纲
                      </h3>
                    </div>
                    <Badge variant={chMeta?.plan_approved ? "sage" : chMeta?.plan ? "amber" : "default"}>
                      {chMeta?.plan_approved ? "已批准" : chMeta?.plan ? "待批注放行" : "未生成"}
                    </Badge>
                  </div>

                  {/* Registered Scenes */}
                  {chMeta?.plan?.scenes && (
                    <div className="flex flex-wrap gap-1.5 border-y border-black/[0.05] py-2">
                      {chMeta.plan.scenes.map((s) => (
                        <span
                          key={s.id}
                          className="rounded-lg bg-[#FAF9F6] border border-black/[0.05] px-2 py-1 text-[11px] text-[#5C574F]"
                        >
                          <strong className="font-mono text-[#5654C7]">{s.id}</strong>{" "}
                          {entityLabel(entities, s.location)}（
                          {s.characters.map((c) => entityLabel(entities, c)).join("、")}）
                        </span>
                      ))}
                    </div>
                  )}

                  {/* Beats with Inline Local Annotations */}
                  <div className="space-y-2">
                    {chMeta?.plan?.beats.map((b, idx) => {
                      const note = beatAnnotations[b.id] || "";
                      const isEditingNote = annotatingBeatId === b.id;

                      return (
                        <div
                          key={b.id}
                          className="rounded-xl border border-black/[0.06] bg-[#FCFBF9] p-2.5 space-y-1.5"
                        >
                          <div className="flex items-center justify-between text-[11px]">
                            <span className="font-mono font-semibold text-[#4745B3]">
                              节拍 {idx + 1} ({b.id} · {b.scene})
                            </span>
                            <button
                              onClick={() =>
                                setAnnotatingBeatId(isEditingNote ? null : b.id)
                              }
                              className="inline-flex items-center gap-1 text-[10.5px] text-[#7A746B] hover:text-[#5654C7] cursor-pointer"
                            >
                              <MessageSquarePlus className="h-3 w-3" />
                              <span>{note ? "修改批注" : "局部批注"}</span>
                            </button>
                          </div>

                          <p className="text-xs leading-relaxed text-[#26231E] select-text">
                            {b.text}
                          </p>

                          {b.threads && b.threads.length > 0 && (
                            <div className="flex flex-wrap gap-1 pt-0.5">
                              {b.threads.map((th, ti) => (
                                <Badge key={ti} variant="sage" className="text-[10px] py-0">
                                  <GitBranch className="h-2.5 w-2.5" />
                                  {th.thread} ·{" "}
                                  {th.kind === "plant"
                                    ? "埋设"
                                    : th.kind === "resolve"
                                    ? "回收"
                                    : "推进"}
                                </Badge>
                              ))}
                            </div>
                          )}

                          {(note || isEditingNote) && (
                            <div className="mt-1 rounded-lg border border-[#5654C7]/20 bg-[#EEF0FC]/50 p-2">
                              {isEditingNote ? (
                                <input
                                  autoFocus
                                  value={note}
                                  onChange={(e) => setBeatAnnotation(b.id, e.target.value)}
                                  onKeyDown={(e) => e.key === "Enter" && setAnnotatingBeatId(null)}
                                  placeholder="输入对该节拍的执笔细节批注（回车保存）…"
                                  className="w-full bg-transparent text-[11px] text-[#353399] focus:outline-none"
                                />
                              ) : (
                                <div className="text-[11px] text-[#353399]">
                                  <span className="font-semibold">作者批注：</span>
                                  {note}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>

                  {!chMeta?.plan && (
                    <p className="text-xs leading-relaxed text-[#7A746B]">
                      这一章还没有细纲：状态机推进到这一章的规划步骤时，由 Architect 按粗纲和当前设定生成。
                    </p>
                  )}

                  {/* Natural Language Feedback & Approve CTA */}
                  {chMeta?.plan && (liveCanApprovePlan ?? !chMeta.plan_approved) && (
                  <div className="space-y-2 border-t border-black/[0.06] pt-2.5">
                    <div className="flex gap-1.5">
                      <input
                        value={beatFeedback}
                        onChange={(e) => setBeatFeedback(e.target.value)}
                        placeholder="输入整体改纲意见让 Architect 重拟…"
                        className="flex-1 rounded-lg border border-black/[0.09] bg-[#FAF9F6] px-2.5 py-1.5 text-xs focus:border-[#5654C7] focus:outline-none"
                      />
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => {
                          reviseBeatSheet(beatFeedback);
                          setBeatFeedback("");
                        }}
                      >
                        重拟
                      </Button>
                    </div>

                    <Button className="w-full" onClick={approveBeatSheetAndDraft}>
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      批准细纲并流转至写稿
                    </Button>
                  </div>
                  )}
                </div>
              </div>
            )}

            {/* ---------- 2. ReviewIssue 审校冲突卡 ---------- */}
            {artifactCardView === "review" && (
              <div className="space-y-2.5">
                {openBlockingIssues.length === 0 ? (
                  <div className="rounded-2xl border border-[#225B3A]/20 bg-white p-4 text-center space-y-2">
                    <CheckCircle2 className="mx-auto h-6 w-6 text-[#225B3A]" />
                    <div className="font-serif text-sm font-semibold text-[#26231E]">
                      本章阻塞级冲突已全部消解
                    </div>
                    <p className="text-xs text-[#6E685F]">
                      一致性、动机认知与细纲覆盖均已通过核验，可前往「回灌卡」勾选增量入库。
                    </p>
                    {!isChCommitted && (
                      <Button
                        size="sm"
                        onClick={() => {
                          setPipelineStage("canon");
                          setArtifactCardView("canon");
                        }}
                      >
                        前往 CanonDiff 回灌确认
                      </Button>
                    )}
                  </div>
                ) : (
                  openBlockingIssues.map((iss, idx) => {
                    const isFocused = focusedIssueId === iss.id;
                    const choice = issueChoices[iss.id] || "approve";
                    const isReproposing = reproposeOpenId === iss.id;

                    return (
                      <div
                        key={iss.id}
                        ref={(el) => {
                          issueCardRefs.current[iss.id] = el;
                        }}
                        onClick={() =>
                          jumpToParagraphAndIssue(iss.pids[0] || null, iss.id)
                        }
                        className={cn(
                          "rounded-2xl border bg-white p-3.5 transition-all cursor-pointer space-y-2.5",
                          isFocused
                            ? "border-[#5654C7] ring-2 ring-[#5654C7]/18 shadow-[0_4px_16px_rgba(86,84,199,0.09)]"
                            : "border-black/[0.07] hover:border-black/[0.15] shadow-[0_2px_8px_rgba(38,35,30,0.03)]"
                        )}
                      >
                        {/* Card Header */}
                        <div className="flex items-center justify-between gap-1.5">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <Badge
                              variant={
                                iss.severity === "high"
                                  ? "rose"
                                  : iss.severity === "medium"
                                  ? "amber"
                                  : "default"
                              }
                            >
                              [{idx + 1}/{openBlockingIssues.length}] #{iss.id} ·{" "}
                              {iss.kind === "continuity"
                                ? "前后文一致性"
                                : iss.kind === "motivation"
                                ? "动机/知情越界"
                                : iss.kind}
                            </Badge>
                            {iss.action === "human" && (
                              <Badge variant="amber">需作者拍板</Badge>
                            )}
                          </div>

                          {/* 4-Kind False Positive Ruling Dropdown */}
                          <div onClick={(e) => e.stopPropagation()}>
                            <DropdownMenu>
                              <DropdownMenuTrigger asChild>
                                <button className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border border-black/[0.07] bg-[#FAF9F6] px-2 py-0.5 text-[10.5px] text-[#5C574F] hover:bg-[#EFECE5] cursor-pointer">
                                  <Scale className="h-3 w-3 shrink-0" />
                                  <span>裁决</span>
                                  <ChevronDown className="h-2.5 w-2.5 shrink-0" />
                                </button>
                              </DropdownMenuTrigger>
                              <DropdownMenuContent align="end" className="w-64">
                                <div className="px-2.5 py-1 text-[10.5px] font-medium text-[#8E887E]">
                                  D13 误报裁决（写回 Canon 防重复报）
                                </div>
                                {RULING_OPTIONS.map((ro) => (
                                  <DropdownMenuItem
                                    key={ro.id}
                                    onClick={() => applyIssueRuling(iss.id, ro.id)}
                                    className="flex flex-col items-start gap-0.5 py-1.5"
                                  >
                                    <span className="font-medium text-[#26231E]">{ro.label}</span>
                                    <span className="text-[10.5px] text-[#7A746B] whitespace-normal">
                                      {ro.desc}
                                    </span>
                                  </DropdownMenuItem>
                                ))}
                              </DropdownMenuContent>
                            </DropdownMenu>
                          </div>
                        </div>

                        {/* Linked Paragraph PID Chips */}
                        {iss.pids.length > 0 && (
                          <div className="flex flex-wrap items-center gap-1">
                            <span className="text-[10.5px] text-[#8E887E]">定位段落：</span>
                            {iss.pids.map((pid) => (
                              <button
                                key={pid}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  jumpToParagraphAndIssue(pid, iss.id);
                                }}
                                className="rounded-md bg-[#EEF0FC] px-1.5 py-0.5 font-mono text-[10.5px] font-medium text-[#4745B3] hover:bg-[#DFE3FA] cursor-pointer"
                              >
                                {pid}
                              </button>
                            ))}
                          </div>
                        )}

                        {/* Editor Diagnosis */}
                        <p className="text-xs leading-relaxed text-[#26231E] select-text">
                          {iss.message}
                        </p>

                        {/* Canon Fact Evidence Provenance */}
                        {iss.facts.length > 0 && (
                          <div className="space-y-1 rounded-xl border border-black/[0.05] bg-[#FAF9F6] p-2.5">
                            <div className="text-[10.5px] font-semibold text-[#6E685F]">
                              违反/关联前文 Canon 证据：
                            </div>
                            {iss.facts.map((f) => (
                              <div
                                key={f.id}
                                className="text-[11px] leading-snug text-[#4A453E] space-y-0.5"
                              >
                                <div>
                                  <span className="font-mono text-[#5654C7]">#{f.id}</span>{" "}
                                  {f.text}
                                </div>
                                {f.quote && (
                                  <div className="pl-2 text-[10.5px] text-[#8E887E] italic">
                                    原句（第{f.source_ch}章）：「{f.quote}」
                                  </div>
                                )}
                              </div>
                            ))}
                          </div>
                        )}

                        {/* Proposal & Alternative Direction Selector */}
                        <div
                          className="space-y-1.5"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <div
                            onClick={() => setIssueChoice(iss.id, "approve")}
                            className={cn(
                              "rounded-xl border p-2.5 text-xs transition-colors cursor-pointer",
                              choice === "approve"
                                ? "border-[#5654C7]/40 bg-[#EEF0FC]/55"
                                : "border-black/[0.06] bg-[#FCFBF9]"
                            )}
                          >
                            <div className="flex items-center justify-between mb-1">
                              <span className="font-semibold text-[11px] text-[#353399]">
                                ▶ 默认执行方案（{iss.edit_mode === "none" ? "保留正文 · 补设定" : "段落 Patch"}）
                              </span>
                              {choice === "approve" && (
                                <Badge variant="default" className="text-[10px] py-0">
                                  已选
                                </Badge>
                              )}
                            </div>
                            <p className="text-[11.5px] leading-relaxed text-[#3B3730]">
                              {iss.proposal}
                            </p>

                            {iss.canon_ops_desc.length > 0 && (
                              <div className="mt-1.5 rounded-lg bg-white/90 px-2 py-1 text-[10.5px] text-[#225B3A] border border-[#225B3A]/15">
                                {iss.canon_ops_desc.map((desc, di) => (
                                  <div key={di}>• 同步写库：{desc}</div>
                                ))}
                              </div>
                            )}
                          </div>

                          {iss.alt && (
                            <div
                              onClick={() => setIssueChoice(iss.id, "alt")}
                              className={cn(
                                "rounded-xl border p-2.5 text-xs transition-colors cursor-pointer",
                                choice === "alt"
                                  ? "border-[#5654C7]/40 bg-[#EEF0FC]/55"
                                  : "border-black/[0.06] bg-[#FCFBF9]"
                              )}
                            >
                              <div className="flex items-center justify-between mb-1">
                                <span className="font-semibold text-[11px] text-[#5C574F]">
                                  ◇ 备选改法（alt）
                                </span>
                                {choice === "alt" && (
                                  <Badge variant="default" className="text-[10px] py-0">
                                    已选
                                  </Badge>
                                )}
                              </div>
                              <p className="text-[11.5px] leading-relaxed text-[#5C574F]">
                                {iss.alt}
                              </p>
                            </div>
                          )}

                          {/* Action Buttons: Approve / Repropose / Ignore */}
                          <div className="flex items-center justify-between pt-1">
                            <button
                              onClick={() =>
                                setReproposeOpenId(isReproposing ? null : iss.id)
                              }
                              className="text-[11px] font-medium text-[#5654C7] hover:underline cursor-pointer"
                            >
                              {isReproposing ? "取消重拟" : "提意见重出方案…"}
                            </button>

                            <button
                              onClick={() =>
                                setIssueChoice(
                                  iss.id,
                                  choice === "ignore" ? "approve" : "ignore"
                                )
                              }
                              className={cn(
                                "rounded-lg px-2 py-0.5 text-[11px] cursor-pointer",
                                choice === "ignore"
                                  ? "bg-[#FCEBEC] text-[#98323B] font-medium"
                                  : "text-[#8E887E] hover:bg-black/[0.04]"
                              )}
                            >
                              {choice === "ignore" ? "已设忽略" : "忽略本条"}
                            </button>
                          </div>

                          {isReproposing && (
                            <div className="mt-1.5 flex gap-1.5">
                              <input
                                autoFocus
                                value={reproposeText}
                                onChange={(e) => setReproposeText(e.target.value)}
                                placeholder="输入你的修改想法，交 Editor 重拟…"
                                className="flex-1 rounded-lg border border-black/[0.1] bg-white px-2.5 py-1 text-xs focus:border-[#5654C7] focus:outline-none"
                              />
                              <Button
                                size="xs"
                                onClick={() => {
                                  reproposeIssuePlan(iss.id, reproposeText);
                                  setReproposeText("");
                                  setReproposeOpenId(null);
                                }}
                              >
                                重拟
                              </Button>
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })
                )}

                {/* Collapsible Editor Auto-Screened False Positives (`action=drop`) */}
                {nonBlockingOrDropped.length > 0 && (
                  <div className="rounded-2xl border border-black/[0.05] bg-white/75 p-3">
                    <button
                      onClick={() => setDroppedOpen((v) => !v)}
                      className="flex w-full items-center justify-between text-xs font-medium text-[#7A746B] cursor-pointer"
                    >
                      <span>
                        Editor 自动筛除误报与已处理项（{nonBlockingOrDropped.length} 条）
                      </span>
                      {droppedOpen ? (
                        <ChevronDown className="h-3.5 w-3.5" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5" />
                      )}
                    </button>

                    {droppedOpen && (
                      <div className="mt-2 space-y-1.5 border-t border-black/[0.05] pt-2">
                        {nonBlockingOrDropped.map((d) => (
                          <div
                            key={d.id}
                            className="rounded-lg bg-[#FAF9F6] px-2.5 py-1.5 text-[11px] text-[#6E685F]"
                          >
                            <span className="font-mono text-[10px] text-[#8E887E]">
                              #{d.id} [{d.status}]
                            </span>{" "}
                            {d.message}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {openBlockingIssues.length > 0 && (
                  <Button
                    className="w-full"
                    onClick={() => {
                      submitReviewAndAdvance();
                      setArtifactCardView("canon");
                    }}
                  >
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                    <span className="truncate">
                      提交审校并进入回灌 ({openBlockingIssues.length} 条)
                    </span>
                  </Button>
                )}
              </div>
            )}

            {/* ---------- 3. CanonDiff 状态回灌卡 ---------- */}
            {artifactCardView === "canon" && (
              <div className="space-y-2.5">
                <div className="rounded-2xl border border-black/[0.07] bg-white p-3.5 shadow-[0_2px_8px_rgba(38,35,30,0.03)] space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-1.5">
                        <Badge variant="sage">CanonDiff 状态回灌卡</Badge>
                        <span className="font-mono text-[10.5px] text-[#8E887E]">
                          已选 {checkedCanonCount}/{totalCanonCheckable}
                        </span>
                      </div>
                      <h3 className="mt-1 font-serif text-sm font-semibold text-[#26231E]">
                        第 {activeCh} 章定稿记忆增量核准
                      </h3>
                    </div>

                    <button
                      onClick={() =>
                        setAllCanonChecks(checkedCanonCount < totalCanonCheckable)
                      }
                      className="text-[11px] font-medium text-[#5654C7] hover:underline cursor-pointer"
                    >
                      {checkedCanonCount < totalCanonCheckable ? "全选" : "全不选"}
                    </button>
                  </div>

                  {!activeExtraction ? (
                    <p className="py-4 text-center text-xs text-[#8E887E]">
                      该章尚未生成抽取缓存
                    </p>
                  ) : (
                    <div className="space-y-3">
                      {/* Group A: Slot Deltas */}
                      <div className="space-y-1.5">
                        <div className="text-[11px] font-semibold text-[#5C574F]">
                          一、封闭槽位状态增量（{activeExtraction.deltas.length} 条）
                        </div>
                        {activeExtraction.deltas.map((d, idx) => {
                          const key = `delta-${idx}`;
                          const checked = Boolean(canonCheckedKeys[key]);
                          return (
                            <div
                              key={key}
                              onClick={() => d.pid && jumpToParagraphAndIssue(d.pid, null)}
                              className={cn(
                                "flex items-start gap-2.5 rounded-xl border p-2.5 transition-colors cursor-pointer",
                                checked
                                  ? "border-[#225B3A]/20 bg-[#E6F2EA]/35"
                                  : "border-black/[0.05] bg-[#FAF9F6] opacity-60"
                              )}
                            >
                              <div
                                className="pt-0.5"
                                onClick={(e) => e.stopPropagation()}
                              >
                                <Checkbox
                                  checked={checked}
                                  onCheckedChange={() => toggleCanonCheck(key)}
                                />
                              </div>
                              <div className="min-w-0 flex-1 space-y-1 text-xs">
                                {!checked && (
                                  <CanonRejectReasonSelect
                                    value={canonRejectReasons[key]}
                                    onChange={(v) => setCanonRejectReason(key, v)}
                                  />
                                )}
                                <div className="flex items-center justify-between gap-1">
                                  <span className="font-semibold text-[#26231E]">
                                    {entityLabel(entities, d.entity)} ·{" "}
                                    {d.key ? `${d.slot}[${d.key}]` : d.slot}
                                  </span>
                                  <Badge
                                    variant={d.op === "set" ? "sage" : "rose"}
                                    className="text-[10px] py-0"
                                  >
                                    {d.op === "set" ? "SET 更新" : "END 结束"}
                                  </Badge>
                                </div>
                                {d.value && (
                                  <p className="text-[11.5px] leading-snug text-[#3B3730]">
                                    {d.value}
                                  </p>
                                )}
                                <div className="flex items-center justify-between text-[10.5px] text-[#7A746B]">
                                  <span className="truncate italic">「{d.quote}」</span>
                                  {d.pid && (
                                    <span className="ml-1 shrink-0 font-mono text-[#5654C7]">
                                      [{d.pid}]
                                    </span>
                                  )}
                                </div>
                              </div>
                            </div>
                          );
                        })}
                      </div>

                      {/* Group B: Foreshadowing Thread Events */}
                      {activeExtraction.threads.length > 0 && (
                        <div className="space-y-1.5">
                          <div className="text-[11px] font-semibold text-[#5C574F]">
                            二、伏笔线索事件（{activeExtraction.threads.length} 条）
                          </div>
                          {activeExtraction.threads.map((t, idx) => {
                            const key = `thread-${idx}`;
                            const checked = Boolean(canonCheckedKeys[key]);
                            return (
                              <div
                                key={key}
                                className="flex items-start gap-2.5 rounded-xl border border-black/[0.06] bg-[#FCFBF9] p-2.5 text-xs"
                              >
                                <Checkbox
                                  checked={checked}
                                  onCheckedChange={() => toggleCanonCheck(key)}
                                />
                                <div className="min-w-0 flex-1 space-y-0.5">
                                  <div className="flex items-center justify-between">
                                    <span className="font-mono text-[11px] font-semibold text-[#4745B3]">
                                      {t.thread}
                                    </span>
                                    <Badge variant="default" className="text-[10px] py-0">
                                      {t.kind === "plant"
                                        ? "首次埋设"
                                        : t.kind === "resolve"
                                        ? "悬念回收"
                                        : "线索推进"}
                                    </Badge>
                                  </div>
                                  <p className="truncate text-[11px] text-[#6E685F] italic">
                                    「{t.quote}」
                                  </p>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}

                      {/* Group C: Proposed Entities & New Aliases */}
                      {(activeExtraction.new_entities.length > 0 ||
                        activeExtraction.new_aliases.length > 0) && (
                        <div className="space-y-1.5">
                          <div className="text-[11px] font-semibold text-[#5C574F]">
                            三、新实体转正与新称呼登记
                          </div>
                          {activeExtraction.new_entities.map((ne, idx) => {
                            const key = `ent-${idx}`;
                            return (
                              <div
                                key={key}
                                className="flex items-start gap-2.5 rounded-xl border border-[#D97706]/25 bg-[#FEF5E7]/45 p-2.5 text-xs"
                              >
                                <Checkbox
                                  checked={Boolean(canonCheckedKeys[key])}
                                  onCheckedChange={() => toggleCanonCheck(key)}
                                />
                                <div className="flex-1">
                                  <div className="font-medium text-[#26231E]">
                                    新实体转正：{ne.name}{" "}
                                    <span className="font-mono text-[10.5px] text-[#7A746B]">
                                      ({ne.id} · {ne.kind})
                                    </span>
                                  </div>
                                  <div className="text-[10.5px] text-[#7A746B] italic">
                                    引句：「{ne.quote}」
                                  </div>
                                </div>
                              </div>
                            );
                          })}
                          {activeExtraction.new_aliases.map((na, idx) => {
                            const key = `alias-${idx}`;
                            return (
                              <div
                                key={key}
                                className="flex items-start gap-2.5 rounded-xl border border-black/[0.06] bg-[#FCFBF9] p-2.5 text-xs"
                              >
                                <Checkbox
                                  checked={Boolean(canonCheckedKeys[key])}
                                  onCheckedChange={() => toggleCanonCheck(key)}
                                />
                                <div className="flex-1">
                                  <div className="font-medium text-[#26231E]">
                                    新别名：{entityLabel(entities, na.entity)} → 「{na.alias}」
                                  </div>
                                  <div className="text-[10.5px] text-[#7A746B] italic">
                                    引句：「{na.quote}」
                                  </div>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}

                      {/* Group D: Open Notes */}
                      {activeExtraction.notes.length > 0 && (
                        <div className="space-y-1.5">
                          <div className="text-[11px] font-semibold text-[#5C574F]">
                            四、开放细节备注（供后续 Context Pack 词面召回，{activeExtraction.notes.length} 条）
                          </div>
                          {activeExtraction.notes.slice(0, 4).map((n, idx) => {
                            const key = `note-${idx}`;
                            return (
                              <div
                                key={key}
                                className="flex items-start gap-2.5 rounded-xl border border-black/[0.05] bg-[#FAF9F6] p-2 text-[11.5px]"
                              >
                                <Checkbox
                                  checked={Boolean(canonCheckedKeys[key])}
                                  onCheckedChange={() => toggleCanonCheck(key)}
                                />
                                <span className="text-[#4A453E]">
                                  <strong>[{entityLabel(entities, n.entity)}]</strong> {n.text}
                                </span>
                              </div>
                            );
                          })}
                        </div>
                      )}

                      {/* Code Hallucination Guardrail Telemetry (`rejected`) */}
                      {activeExtraction.rejected.length > 0 && (
                        <div className="rounded-xl border border-black/[0.06] bg-[#F5F3EE] p-2.5">
                          <button
                            onClick={() => setRejectedOpen((v) => !v)}
                            className="flex w-full items-center justify-between font-mono text-[11px] text-[#7A746B] cursor-pointer"
                          >
                            <span className="inline-flex items-center gap-1.5">
                              <ShieldX className="h-3.5 w-3.5 text-[#98323B]" />
                              <span>
                                D9 代码防幻觉护栏已拦截 {activeExtraction.rejected.length} 条不合格项
                              </span>
                            </span>
                            {rejectedOpen ? (
                              <ChevronDown className="h-3 w-3" />
                            ) : (
                              <ChevronRight className="h-3 w-3" />
                            )}
                          </button>

                          {rejectedOpen && (
                            <div className="mt-2 space-y-1 border-t border-black/[0.06] pt-2 font-mono text-[10.5px] text-[#6E685F]">
                              {activeExtraction.rejected.map((rej, ri) => (
                                <div key={ri} className="rounded bg-white/80 px-2 py-1">
                                  <span className="text-[#98323B]">[{rej.kind} 拒收]</span>{" "}
                                  原因：{rej.why}
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}

                  <Button
                    className="w-full"
                    disabled={isChCommitted}
                    onClick={commitCanonWriteback}
                  >
                    <DatabaseZap className="h-4 w-4 shrink-0" />
                    <span className="truncate">
                      {isChCommitted
                        ? `第 ${activeCh} 章增量已回灌入库`
                        : `确认回灌勾选的 ${checkedCanonCount} 项至设定库`}
                    </span>
                  </Button>
                  {afterCanon && !isChCommitted && (
                    <p className="text-[11px] leading-relaxed text-[#7A746B]">提交后{afterCanon}</p>
                  )}

                  {isChCommitted && liveBookDone && (
                    <Button
                      className="w-full"
                      variant="sage"
                      onClick={() => {
                        useStudioStore.getState().setWorkspaceMode("director");
                        useStudioStore.getState().setCenterView("series");
                      }}
                    >
                      <Play className="h-3.5 w-3.5 shrink-0" />
                      <span className="truncate">本部已写完 · 去连载管理新开一部</span>
                    </Button>
                  )}

                  {isChCommitted && !liveBookDone && (
                    <Button
                      className="w-full"
                      variant="sage"
                      onClick={startNextChapter}
                    >
                      <Play className="h-3.5 w-3.5 shrink-0" />
                      <span className="truncate">
                        开启第 {activeCh + 1} 章规划与写作
                      </span>
                    </Button>
                  )}
                </div>
              </div>
            )}
          </div>
        </TabsContent>

        {/* ==================== TAB 2: CONTEXT @ & BUDGET TELEMETRY ==================== */}
        <TabsContent value="context" className="flex flex-1 flex-col overflow-y-auto pr-0.5 pb-4 space-y-3">
          {/* Quick Pin Entity Input */}
          <div className="rounded-2xl border border-black/[0.07] bg-white p-3 shadow-2xs space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-[#26231E]">
                本章引用设定卡（本章开写前的生效态）
              </span>
              <button
                onClick={() => setCenterView("knowledge")}
                className="inline-flex items-center gap-1 text-[11px] text-[#5654C7] hover:underline cursor-pointer"
              >
                <span>打开全库</span>
                <ExternalLink className="h-3 w-3" />
              </button>
            </div>

            <div className="relative">
              <input
                value={pinSearch}
                onChange={(e) => setPinSearch(e.target.value)}
                placeholder="输入角色/地点/器物名钉入参考栏…"
                className="w-full rounded-xl border border-black/[0.09] bg-[#FAF9F6] px-3 py-1.5 text-xs focus:border-[#5654C7] focus:outline-none"
              />
              {unpinnedSearchMatches.length > 0 && (
                <div className="mt-1 rounded-xl border border-black/[0.08] bg-white p-1 shadow-md">
                  {unpinnedSearchMatches.map((e) => (
                    <button
                      key={e.id}
                      onClick={() => {
                        pinEntity(e.id);
                        setPinSearch("");
                      }}
                      className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs hover:bg-[#EEF0FC] cursor-pointer"
                    >
                      <span className="font-medium text-[#26231E]">
                        {e.name} <span className="font-mono text-[10px] text-[#8E887E]">{e.id}</span>
                      </span>
                      <Plus className="h-3.5 w-3.5 text-[#5654C7]" />
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Pinned Entity Live Cards */}
          {pinnedEntityIds.map((eid) => {
            const ent = entities.find((e) => e.id === eid);
            if (!ent) return null;
            const entFacts = getStateBefore(facts, activeCh, eid, chapterSeq);

            return (
              <div
                key={eid}
                className="rounded-2xl border border-black/[0.07] bg-white p-3.5 shadow-2xs space-y-2"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1.5">
                    <span className="font-serif text-sm font-semibold text-[#26231E]">
                      @{ent.name}
                    </span>
                    <span className="font-mono text-[10.5px] text-[#8E887E]">{ent.id}</span>
                  </div>
                  <button
                    onClick={() => unpinEntity(eid)}
                    className="rounded-md p-1 text-[#9E988E] hover:bg-black/[0.05] hover:text-[#26231E] cursor-pointer"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </div>

                {ent.aliases.length > 0 && (
                  <div className="text-[11px] text-[#7A746B]">
                    登记称呼：{ent.aliases.join("、")}
                  </div>
                )}

                <div className="space-y-1 border-t border-black/[0.05] pt-2">
                  {entFacts.length === 0 ? (
                    <div className="text-[11px] text-[#9E988E]">当前章前暂无显式槽位约束</div>
                  ) : (
                    entFacts.map((f) => (
                      <div key={f.id} className="text-[11.5px] leading-snug">
                        <span className="text-[#7A746B]">
                          {f.key ? `${f.slot}[${entityLabel(entities, f.key)}]` : f.slot}：
                        </span>
                        <span className="font-medium text-[#26231E]">
                          {f.slot === "位置" ? entityLabel(entities, f.value) : f.value}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            );
          })}

          {/* Context Pack 10,000-Char Budget Inspector (`context.py` D10) */}
          <div className="rounded-2xl border border-black/[0.07] bg-white p-3.5 shadow-2xs space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#26231E]">
                <Layers className="h-3.5 w-3.5 text-[#5654C7]" />
                Writer Context Pack 预算分配
              </span>
              <span className="font-mono text-[10.5px] text-[#5654C7]">
                {activeContextPack.reduce((a, b) => a + b.chars, 0).toLocaleString()} / 10,000 字
              </span>
            </div>

            <div className="space-y-1.5">
              {activeContextPack.map((sec, idx) => (
                <div key={idx} className="space-y-0.5">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="truncate text-[#5C574F]">
                      {idx + 1}. {sec.name.split("（")[0]}
                    </span>
                    <span className="font-mono text-[10.5px] text-[#8E887E]">
                      {sec.chars} 字 {sec.truncated ? "(截断)" : ""}
                    </span>
                  </div>
                  <div className="h-1 w-full overflow-hidden rounded-full bg-[#F2EFE9]">
                    <div
                      className="h-full rounded-full bg-[#5654C7]/75"
                      style={{ width: `${Math.min(100, Math.max(4, (sec.chars / 3200) * 100))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </TabsContent>

        {/* ==================== TAB 3: SUPER-AGENT ROUTER COPILOT ==================== */}
        <TabsContent value="copilot" className="flex flex-1 flex-col overflow-hidden">
          {/* Quick Intent Prompt Pills */}
          <div className="mb-2 flex gap-1.5 overflow-x-auto pb-1 shrink-0">
            {QUICK_ROUTER_PROMPTS.map((p) => (
              <button
                key={p}
                onClick={() => sendCopilotCommand(p)}
                className="shrink-0 rounded-full border border-black/[0.07] bg-white px-2.5 py-1 text-[11px] text-[#4A453E] hover:border-[#5654C7]/35 hover:bg-[#EEF0FC]/50 cursor-pointer"
              >
                {p}
              </button>
            ))}
          </div>

          {/* Router Conversation Feed */}
          <div className="flex-1 space-y-2.5 overflow-y-auto pr-0.5 pb-3 select-text">
            {copilotMessages.map((msg) => (
              <div
                key={msg.id}
                className={cn(
                  "rounded-2xl p-3 text-xs space-y-2",
                  msg.role === "author"
                    ? "ml-6 bg-[#5654C7] text-white"
                    : "mr-1 border border-black/[0.07] bg-white text-[#26231E] shadow-2xs"
                )}
              >
                {msg.telemetry && (
                  <TelemetryBar
                    summary={`intent:${msg.telemetry.intent} · ${msg.telemetry.latencyMs}ms · ${
                      msg.telemetry.charsIn + msg.telemetry.charsOut
                    } chars`}
                    details={Object.entries(msg.telemetry.slots).map(([k, v]) => ({
                      label: `slot.${k}`,
                      value: JSON.stringify(v),
                    }))}
                  />
                )}

                <p className="leading-relaxed whitespace-pre-line">{msg.text}</p>

                {/* SQL Fact Evidence Card (`query` intent) */}
                {msg.factsCard && msg.factsCard.length > 0 && (
                  <div className="space-y-1.5 rounded-xl bg-[#FAF9F6] p-2.5 border border-black/[0.05]">
                    {msg.factsCard.map((f) => (
                      <div key={f.id} className="text-[11px] space-y-0.5 border-b border-black/[0.04] pb-1.5 last:border-none last:pb-0">
                        <div className="font-medium text-[#26231E]">
                          <span className="font-mono text-[#5654C7]">#{f.id}</span> {f.text}
                        </div>
                        {f.quote && (
                          <div className="text-[10.5px] text-[#7A746B] italic flex items-start gap-1">
                            <Quote className="h-2.5 w-2.5 mt-0.5 shrink-0" />
                            <span>第{f.source_ch}章：「{f.quote}」</span>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {/* Proposed Task Confirmation Card (`change_setting` / `rewrite` / `adjust_outline`) */}
                {msg.taskProposal && (
                  <div className="rounded-xl border border-[#5654C7]/25 bg-[#EEF0FC]/45 p-2.5 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-[10.5px] font-semibold text-[#353399]">
                        Task #{msg.taskProposal.id} · {msg.taskProposal.kind}
                      </span>
                      <Badge
                        variant={
                          msg.taskProposal.status === "proposed"
                            ? "amber"
                            : msg.taskProposal.status === "cancelled"
                            ? "neutral"
                            : "sage"
                        }
                      >
                        {msg.taskProposal.status === "proposed"
                          ? "待确认预览"
                          : msg.taskProposal.status === "cancelled"
                          ? "已取消"
                          : "已确认入队"}
                      </Badge>
                    </div>
                    <p className="text-[11px] leading-relaxed text-[#3B3730] whitespace-pre-line">
                      {msg.taskProposal.preview}
                    </p>
                    {msg.taskProposal.status === "proposed" && (
                      <div className="flex gap-1.5 pt-0.5">
                        <Button
                          size="xs"
                          onClick={() => confirmRouterTask(msg.id, msg.taskProposal!.id)}
                        >
                          {msg.taskProposal.kind === "adjust_style" || msg.taskProposal.kind === "adjust_outline"
                            ? "确认执行"
                            : "确认执行并扫描影响"}
                        </Button>
                        <Button
                          variant="outline"
                          size="xs"
                          onClick={() => cancelRouterTask(msg.id, msg.taskProposal!.id)}
                        >
                          取消
                        </Button>
                      </div>
                    )}
                  </div>
                )}

                {/* Cross-Chapter Impact Sweep Card (`impact.py`) */}
                {msg.impactReport && (
                  <div className="rounded-xl border border-[#D97706]/25 bg-[#FEF5E7]/45 p-2.5 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-semibold text-[#9A5B13]">
                        跨章影响报告（{msg.impactReport.chapters.length} 章受影响）
                      </span>
                      <button
                        onClick={() => setCenterView("impact")}
                        className="text-[10.5px] font-medium text-[#5654C7] hover:underline cursor-pointer"
                      >
                        宽屏对比 →
                      </button>
                    </div>

                    {msg.impactReport.chapters.map((ic) => (
                      <div
                        key={ic.ch}
                        className="rounded-lg bg-white p-2 border border-black/[0.06] space-y-1"
                      >
                        <div className="flex items-center justify-between text-[11px]">
                          <span className="font-semibold">
                            第 {ic.ch} 章 · [{ic.pid}]
                          </span>
                          <select
                            disabled={msg.impactReport?.swept}
                            value={ic.decision}
                            onChange={(e) =>
                              setImpactChapterDecision(
                                msg.id,
                                ic.ch,
                                e.target.value as "auto" | "manual" | "keep"
                              )
                            }
                            className="rounded border border-black/[0.1] bg-[#FAF9F6] px-1.5 py-0.5 text-[10.5px]"
                          >
                            <option value="auto">自动 Patch</option>
                            <option value="manual">作者手改</option>
                            <option value="keep">保留原文</option>
                          </select>
                        </div>
                        <p className="text-[10.5px] text-[#7A746B] line-clamp-2">{ic.message}</p>
                      </div>
                    ))}

                    {!msg.impactReport.swept ? (
                      <Button
                        size="sm"
                        className="w-full"
                        onClick={() => executeImpactSweep(msg.id)}
                      >
                        <Play className="h-3 w-3" />
                        执行单向连锁修复（Sweep）
                      </Button>
                    ) : (
                      <div className="text-center text-[11px] font-medium text-[#225B3A]">
                        ✓ 已按单向顺序修复受影响章节并重放 Canon
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))}
            <div ref={chatBottomRef} />
          </div>

          {/* Bottom Command Input */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!copilotInput.trim()) return;
              sendCopilotCommand(copilotInput);
              setCopilotInput("");
            }}
            className="mt-1.5 flex items-center gap-1.5 rounded-2xl border border-black/[0.09] bg-white p-1.5 shadow-xs shrink-0"
          >
            <Sparkles className="ml-1.5 h-3.5 w-3.5 shrink-0 text-[#5654C7]" />
            <input
              value={copilotInput}
              onChange={(e) => setCopilotInput(e.target.value)}
              placeholder="输入自然语言指令（查状态 / 改设定 / 调粗纲 / 重写）…"
              className="flex-1 bg-transparent text-xs text-[#26231E] placeholder:text-[#9E988E] focus:outline-none"
            />
            <Button type="submit" size="icon" className="h-7 w-7 rounded-xl">
              <Send className="h-3.5 w-3.5" />
            </Button>
          </form>
        </TabsContent>
      </Tabs>
    </aside>
  );
}
