"use client";

import React, { useState } from "react";
import {
  Compass,
  FileEdit,
  ShieldCheck,
  DatabaseZap,
  CheckCircle2,
  AlertTriangle,
  Sparkles,
  Feather,
  GitBranch,
  ArrowRight,
  Send,
  Play,
} from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";
import { entityLabel } from "@/lib/canonEngine";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { TelemetryBar } from "./TelemetryBar";
import { StyleWorkshopView } from "./StyleWorkshopView";
import { BookApprovalTrail } from "./ApprovalTrail";
import { cn } from "@/lib/utils";

export function DirectorStageView() {
  const {
    centerView,
    setCenterView,
    setWorkspaceMode,
    liveSnapshot,
    dataSourceMode,
    activeCh,
    selectChapter,
    chapters,
    pipelineStage,
    setPipelineStage,
    bible,
    bibleApproved,
    outline,
    outlineApproved,
    styleProfile,
    entities,
    activeIssues,
    issueChoices,
    setIssueChoice,
    submitReviewAndAdvance,
    activeExtraction,
    canonCommittedChs,
    commitCanonWriteback,
    approveBeatSheetAndDraft,
    runCheckFromDraft,
    reviseGlobalPlan,
    approveGlobalPlan,
    jumpToParagraphAndIssue,
    copilotMessages,
    setImpactChapterDecision,
    executeImpactSweep,
    spentChars,
    startNextChapter,
  } = useStudioStore();

  const [feedbackInput, setFeedbackInput] = useState("");

  const activeChMeta = chapters.find((c) => c.ch === activeCh);
  const openBlocking = activeIssues.filter(
    (i) => i.status === "open" && i.action !== "drop" && i.action !== "none"
  );

  // 1. Global Bible Widescreen Review
  if (centerView === "bible") {
    return (
      <div className="flex h-full flex-col overflow-y-auto bg-[#FCFBF9] px-8 py-6">
        <div className="mx-auto w-full max-w-5xl space-y-6 pb-16">
          <div className="flex items-start justify-between gap-4 border-b border-black/[0.06] pb-4">
            <div>
              <div className="flex items-center gap-2">
                <Badge variant={bibleApproved ? "sage" : "amber"}>
                  {bibleApproved ? "已批准入库" : "AWAIT_BIBLE · 待作者审批"}
                </Badge>
                <span className="font-mono text-xs text-[#8E887E]">architect_bible · typed schema</span>
              </div>
              <h1 className="mt-1.5 font-serif text-2xl font-bold text-[#26231E]">
                世界圣经审阅：《{bible.title}》
              </h1>
              <BookApprovalTrail gates={["bible", "onboard"]} className="mt-2" />
            </div>
            <div className="flex items-center gap-2">
              {!bibleApproved && (
                <Button onClick={() => approveGlobalPlan("bible")}>
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  批准设定集
                </Button>
              )}
              <Button
                variant="outline"
                onClick={() => {
                  setWorkspaceMode("writer");
                  setCenterView("chapter");
                }}
              >
                切回写作台
              </Button>
            </div>
          </div>

          {/* Core Premise Card */}
          <div className="rounded-2xl border border-black/[0.07] bg-white p-5 shadow-2xs">
            <h3 className="text-xs font-semibold tracking-wider text-[#8E887E] uppercase mb-2">
              核心故事前提（Premise）
            </h3>
            <p className="literary-prose text-[15px] leading-relaxed text-[#26231E]">
              {bible.premise}
            </p>
            <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-black/[0.05] pt-3">
              <span className="text-xs font-medium text-[#6E685F]">修行境界体系：</span>
              {bible.realms.map((r, i) => (
                <React.Fragment key={r}>
                  <Badge variant="default">{r}</Badge>
                  {i < bible.realms.length - 1 && <span className="text-xs text-[#9E988E]">→</span>}
                </React.Fragment>
              ))}
            </div>
          </div>

          {/* Entities + Threads Grid */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="rounded-2xl border border-black/[0.07] bg-white p-5 shadow-2xs">
              <h3 className="text-xs font-semibold tracking-wider text-[#8E887E] uppercase mb-3">
                开书登记实体（{bible.entities.length} 个）
              </h3>
              <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                {bible.entities.map((e) => (
                  <div
                    key={e.id}
                    className="flex items-center justify-between rounded-xl bg-[#FAF9F6] px-3 py-2 text-xs"
                  >
                    <div>
                      <span className="font-semibold text-[#26231E]">{e.name}</span>
                      <span className="ml-1.5 font-mono text-[10.5px] text-[#8E887E]">{e.id}</span>
                      {e.aliases?.length ? (
                        <span className="ml-2 text-[11px] text-[#7A746B]">
                          （{e.aliases.join(" / ")}）
                        </span>
                      ) : null}
                    </div>
                    <Badge variant="neutral">{e.kind}</Badge>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-2xl border border-black/[0.07] bg-white p-5 shadow-2xs">
              <h3 className="text-xs font-semibold tracking-wider text-[#8E887E] uppercase mb-3">
                长程伏笔规划（{bible.threads.length} 条）
              </h3>
              <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                {bible.threads.map((t) => (
                  <div
                    key={t.id}
                    className="rounded-xl bg-[#FAF9F6] px-3 py-2 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-[10.5px] text-[#5654C7]">{t.id}</span>
                      <span className="text-[11px] text-[#7A746B]">
                        第 {t.plant_ch} 章埋 → 第 {t.payoff_ch} 章收
                      </span>
                    </div>
                    <div className="mt-0.5 font-medium text-[#26231E]">{t.title}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Natural Language Revision Bar */}
          <div className="rounded-2xl border border-[#5654C7]/20 bg-white p-4 shadow-xs">
            <div className="mb-2 text-xs font-medium text-[#3B3730]">
              向 Story Architect 提交设定修订意见（对应 <code className="font-mono text-[11px]">POST /api/plans/bible/revise</code>）
            </div>
            <div className="flex gap-2">
              <input
                value={feedbackInput}
                onChange={(e) => setFeedbackInput(e.target.value)}
                placeholder="例如：给洛七补充一条擅长辨认北境奇毒的设定，或微调白鸦楼的暗拍规矩…"
                className="flex-1 rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
              />
              <Button
                onClick={() => {
                  reviseGlobalPlan("bible", feedbackInput);
                  setFeedbackInput("");
                }}
              >
                <Send className="h-3.5 w-3.5" />
                重拟设定集
              </Button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // 2. Global 30-Chapter Outline Widescreen Review
  if (centerView === "outline") {
    return (
      <div className="flex h-full flex-col overflow-y-auto bg-[#FCFBF9] px-8 py-6">
        <div className="mx-auto w-full max-w-5xl space-y-5 pb-16">
          <div className="flex items-center justify-between border-b border-black/[0.06] pb-4">
            <div>
              <div className="flex items-center gap-2">
                <Badge variant={outlineApproved ? "sage" : "amber"}>
                  {outlineApproved ? "粗纲已锁定" : "AWAIT_OUTLINE · 待批准"}
                </Badge>
                <span className="text-xs text-[#7A746B]">点击任意章节可直接切入该章写作台</span>
              </div>
              <h1 className="mt-1 font-serif text-2xl font-bold text-[#26231E]">
                《{bible.title}》全书章节粗纲（共 {outline.chapters.length} 章）
              </h1>
              <BookApprovalTrail gates={["outline", "onboard"]} className="mt-2" />
            </div>
            {!outlineApproved && (
              <Button onClick={() => approveGlobalPlan("outline")}>
                批准全书粗纲
              </Button>
            )}
          </div>

          {/* 新开的一部在粗纲审批点：引入的别部配角和本部新线索随粗纲一起批（D37、D41） */}
          {(() => {
            const nb = dataSourceMode === "live" ? liveSnapshot?.books.find((b) => b.active && b.outline && !b.outline.approved) : undefined;
            if (!nb || !nb.outline) return null;
            const name = (id: string) => liveSnapshot?.entities.find((e) => e.id === id)?.name || id;
            return (
              <div className="rounded-2xl border border-[#9A5B13]/20 bg-[#FEF5E7]/60 p-4 text-xs text-[#7A4A12] space-y-1">
                <div className="font-semibold">
                  本次审批的是《{nb.title || `第 ${nb.seq} 部`}》第 {nb.first_ch}–{nb.last_ch} 章，批准后同时生效：
                </div>
                <div>
                  引入的别部配角：{nb.outline.cast_import.length ? nb.outline.cast_import.map(name).join("、") : "（无）"}
                  <span className="text-[#9A5B13]/70">（没引入的别部配角在本部不可见）</span>
                </div>
                <div>
                  本部新登记的线索：
                  {nb.outline.threads.length
                    ? nb.outline.threads.map((t) => `${t.title}${t.scope === "series" ? "（跨部）" : ""}`).join("、")
                    : "（无）"}
                </div>
              </div>
            );
          })()}

          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {outline.chapters.map((c) => {
              const isFinal = canonCommittedChs.includes(c.ch);
              return (
                <div
                  key={c.ch}
                  onClick={() => {
                    selectChapter(c.ch);
                    setWorkspaceMode("writer");
                  }}
                  className="group rounded-2xl border border-black/[0.07] bg-white p-4 transition-all hover:border-[#5654C7]/35 hover:shadow-sm cursor-pointer"
                >
                  <div className="flex items-center justify-between gap-2 mb-1.5">
                    <span className="font-serif text-sm font-semibold text-[#26231E] group-hover:text-[#4745B3]">
                      第 {c.ch} 章 · 《{c.title}》
                    </span>
                    <div className="flex items-center gap-1.5">
                      {c.act && <Badge variant="neutral">{c.act}</Badge>}
                      {isFinal && <Badge variant="sage">已定稿</Badge>}
                    </div>
                  </div>
                  <p className="text-xs leading-relaxed text-[#5C574F]">{c.summary}</p>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    );
  }

  // 3. Global Style Workshop & Character Voice Hub
  if (centerView === "style") {
    return <StyleWorkshopView />;
  }

  // 4. Impact Sweep Widescreen View
  const latestImpactMsg = [...copilotMessages].reverse().find((m) => m.impactReport);
  if (centerView === "impact" && latestImpactMsg?.impactReport) {
    const report = latestImpactMsg.impactReport;
    return (
      <div className="flex h-full flex-col overflow-y-auto bg-[#FCFBF9] px-8 py-6">
        <div className="mx-auto w-full max-w-4xl space-y-5 pb-16">
          <div className="flex items-center justify-between border-b border-black/[0.06] pb-4">
            <div>
              <Badge variant="amber">D20/D21 · 改设定单向连锁扫描（Impact Sweep）</Badge>
              <h1 className="mt-1.5 font-serif text-xl font-bold text-[#26231E]">
                跨章一致性影响报告（自第 {report.fromCh} 章起单向收敛）
              </h1>
              <p className="mt-1 text-xs text-[#6E685F]">{report.summary}</p>
            </div>
            {!report.swept ? (
              <Button onClick={() => executeImpactSweep(latestImpactMsg.id)}>
                <Play className="h-3.5 w-3.5" />
                按所选策略执行单向修复
              </Button>
            ) : (
              <Badge variant="sage">已完成连锁修复并重放 Canon</Badge>
            )}
          </div>

          <div className="space-y-3">
            {report.chapters.map((item) => (
              <div
                key={item.ch}
                className="rounded-2xl border border-black/[0.08] bg-white p-5 shadow-2xs space-y-3"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="font-serif text-sm font-semibold text-[#26231E]">
                      第 {item.ch} 章《{item.title}》
                    </span>
                    <span className="font-mono text-xs text-[#8E887E]">
                      v{item.version} · [{item.pid}]
                    </span>
                  </div>

                  <div className="inline-flex rounded-xl bg-[#F2EFE9] p-0.5 text-xs">
                    {(["auto", "manual", "keep"] as const).map((opt) => (
                      <button
                        key={opt}
                        disabled={report.swept}
                        onClick={() => setImpactChapterDecision(latestImpactMsg.id, item.ch, opt)}
                        className={cn(
                          "rounded-lg px-2.5 py-1 text-xs font-medium transition-all cursor-pointer",
                          item.decision === opt
                            ? "bg-white text-[#26231E] shadow-2xs"
                            : "text-[#6E685F]"
                        )}
                      >
                        {opt === "auto" ? "自动 Patch" : opt === "manual" ? "作者手改" : "保留原样"}
                      </button>
                    ))}
                  </div>
                </div>

                <p className="text-xs text-[#98323B] bg-[#FCEBEC]/60 rounded-lg px-3 py-1.5">
                  {item.message}
                </p>

                <div className="grid grid-cols-1 gap-2 md:grid-cols-2 text-xs">
                  <div className="rounded-xl bg-[#FCEBEC]/45 p-3 border border-[#98323B]/15">
                    <div className="text-[10.5px] font-mono text-[#98323B] mb-1">原定稿段落</div>
                    <p className="literary-prose text-xs line-through decoration-[#98323B]/50">
                      {item.quote}
                    </p>
                  </div>
                  <div className="rounded-xl bg-[#E6F2EA]/55 p-3 border border-[#225B3A]/15">
                    <div className="text-[10.5px] font-mono text-[#225B3A] mb-1">
                      {item.repaired ? "已落盘新版本段落" : "Writer 拟定 Patch 预览"}
                    </div>
                    <p className="literary-prose text-xs text-[#225B3A]">{item.proposedPatch}</p>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  }

  // 5. Default Director Stage: Chapter 4-Stage Pipeline & Centralized Widescreen Artifact Deck
  const stageCards: Array<{
    id: "plan" | "draft" | "review" | "canon";
    title: string;
    actor: string;
    desc: string;
    icon: React.ComponentType<{ className?: string }>;
  }> = [
    {
      id: "plan",
      title: "1. 规划 · BeatSheet",
      actor: "Story Architect",
      desc: `${activeChMeta?.plan?.scenes.length || 0} 个场景 / ${
        activeChMeta?.plan?.beats.length || 0
      } 个节拍`,
      icon: Compass,
    },
    {
      id: "draft",
      title: "2. 写稿 · Draft",
      actor: "Chapter Writer",
      desc: "装载 10,000 字 Context Pack 隔离执笔",
      icon: FileEdit,
    },
    {
      id: "review",
      title: "3. 审校 · Triage & Patch",
      actor: "Detectors + Editor",
      desc:
        openBlocking.length > 0
          ? `${openBlocking.length} 条阻塞冲突待拍板`
          : "阻塞冲突已清零",
      icon: ShieldCheck,
    },
    {
      id: "canon",
      title: "4. 回灌 · CanonDiff",
      actor: "Continuity Manager",
      desc: `${activeExtraction?.deltas.length || 0} 条增量 / ${
        activeExtraction?.threads.length || 0
      } 条伏笔`,
      icon: DatabaseZap,
    },
  ];

  return (
    <div className="flex h-full flex-col overflow-y-auto bg-[#FCFBF9] px-8 py-6">
      <div className="mx-auto w-full max-w-5xl space-y-6 pb-20">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div>
            <div className="flex items-center gap-2 text-xs text-[#7A746B]">
              <span>导演台 · 单章流水线全景总控</span>
              <span>·</span>
              <span>{activeChMeta?.act}</span>
            </div>
            <h1 className="mt-1 font-serif text-2xl font-bold text-[#26231E]">
              第 {activeCh} 章《{activeChMeta?.title}》集中审批台
            </h1>
          </div>

          <Button variant="outline" onClick={() => setWorkspaceMode("writer")}>
            进入沉浸写作台
            <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </div>

        <TelemetryBar
          summary={`state_machine: deterministic · 当前阶段 ${pipelineStage.toUpperCase()} · 全书累计消耗 ${spentChars.toLocaleString()} 字符`}
          details={[
            { label: "调度原则", value: "D1 确定性状态机推进（LLM 不参与主流程跳转）" },
            { label: "Worker 隔离", value: "D2 独立 Session + 工具白名单 + Typed Schema 校验" },
          ]}
        />

        {/* 4-Stage Widescreen Stepper Cards */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {stageCards.map((sc) => {
            const Icon = sc.icon;
            const active = pipelineStage === sc.id;
            return (
              <button
                key={sc.id}
                onClick={() => setPipelineStage(sc.id)}
                className={cn(
                  "flex flex-col items-start gap-1.5 rounded-2xl border p-4 text-left transition-all cursor-pointer",
                  active
                    ? "border-[#5654C7] bg-[#EEF0FC]/65 shadow-xs"
                    : "border-black/[0.07] bg-white hover:border-black/[0.15]"
                )}
              >
                <div className="flex w-full items-center justify-between">
                  <span className="flex h-7 w-7 items-center justify-center rounded-xl bg-[#5654C7]/12 text-[#5654C7]">
                    <Icon className="h-4 w-4" />
                  </span>
                  <span className="font-mono text-[10px] text-[#8E887E]">{sc.actor}</span>
                </div>
                <div className="mt-1 text-xs font-semibold text-[#26231E]">{sc.title}</div>
                <div className="text-[11px] text-[#6E685F]">{sc.desc}</div>
              </button>
            );
          })}
        </div>

        {/* Widescreen Centralized Artifact Approval Workspace */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          {/* Left 5 cols: BeatSheet Overview */}
          <div className="lg:col-span-5 rounded-2xl border border-black/[0.07] bg-white p-5 shadow-2xs space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="font-serif text-sm font-semibold text-[#26231E]">
                本章 BeatSheet 细纲节拍
              </h3>
              <Badge variant={activeChMeta?.plan_approved ? "sage" : "amber"}>
                {activeChMeta?.plan_approved ? "已放行" : "待审批"}
              </Badge>
            </div>
            <div className="space-y-2 max-h-[380px] overflow-y-auto pr-1">
              {activeChMeta?.plan?.beats.map((b) => (
                <div
                  key={b.id}
                  className="rounded-xl border border-black/[0.05] bg-[#FAF9F6] p-3 text-xs space-y-1"
                >
                  <div className="flex items-center justify-between font-mono text-[10.5px] text-[#5654C7]">
                    <span>
                      {b.id} · 场景 {b.scene}
                    </span>
                    {b.threads?.map((th) => (
                      <span key={th.thread} className="inline-flex items-center gap-0.5 text-[#225B3A]">
                        <GitBranch className="h-2.5 w-2.5" />
                        {th.thread} ({th.kind})
                      </span>
                    ))}
                  </div>
                  <p className="leading-relaxed text-[#3B3730]">{b.text}</p>
                </div>
              ))}
            </div>
            {pipelineStage === "plan" && (
              <Button className="w-full" onClick={approveBeatSheetAndDraft}>
                批准细纲并推进至 Writer 写稿
              </Button>
            )}
            {pipelineStage === "draft" && (
              <Button className="w-full" onClick={runCheckFromDraft}>
                触发检测流水线与 Editor 分诊
              </Button>
            )}
          </div>

          {/* Right 7 cols: Centralized Review Issues & Canon Writeback Summary */}
          <div className="lg:col-span-7 rounded-2xl border border-black/[0.07] bg-white p-5 shadow-2xs space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-serif text-sm font-semibold text-[#26231E]">
                审校冲突决议与定稿回灌总控
              </h3>
              {openBlocking.length > 0 ? (
                <Badge variant="amber">{openBlocking.length} 条待决</Badge>
              ) : canonCommittedChs.includes(activeCh) ? (
                <Badge variant="sage">已完成定稿回灌</Badge>
              ) : (
                <Badge variant="default">待确认回灌</Badge>
              )}
            </div>

            {openBlocking.length > 0 ? (
              <div className="space-y-3">
                {openBlocking.map((iss) => {
                  const choice = issueChoices[iss.id] || "approve";
                  return (
                    <div
                      key={iss.id}
                      className="rounded-xl border border-black/[0.07] bg-[#FCFBF9] p-3.5 space-y-2"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <Badge variant={iss.severity === "high" ? "rose" : "amber"}>
                            #{iss.id} · {iss.severity.toUpperCase()} · {iss.kind}
                          </Badge>
                          {iss.pids.slice(0, 3).map((pid) => (
                            <button
                              key={pid}
                              onClick={() => {
                                setWorkspaceMode("writer");
                                jumpToParagraphAndIssue(pid, iss.id);
                              }}
                              className="font-mono text-[10.5px] text-[#5654C7] hover:underline cursor-pointer"
                            >
                              [{pid}]
                            </button>
                          ))}
                        </div>

                        <div className="inline-flex rounded-lg bg-[#EFECE5] p-0.5 text-[11px]">
                          <button
                            onClick={() => setIssueChoice(iss.id, "approve")}
                            className={cn(
                              "rounded-md px-2 py-0.5 cursor-pointer",
                              choice === "approve" && "bg-white font-medium text-[#26231E] shadow-2xs"
                            )}
                          >
                            采纳默认
                          </button>
                          {iss.alt && (
                            <button
                              onClick={() => setIssueChoice(iss.id, "alt")}
                              className={cn(
                                "rounded-md px-2 py-0.5 cursor-pointer",
                                choice === "alt" && "bg-white font-medium text-[#26231E] shadow-2xs"
                              )}
                            >
                              选备选
                            </button>
                          )}
                          <button
                            onClick={() => setIssueChoice(iss.id, "ignore")}
                            className={cn(
                              "rounded-md px-2 py-0.5 cursor-pointer",
                              choice === "ignore" && "bg-white font-medium text-[#98323B] shadow-2xs"
                            )}
                          >
                            忽略
                          </button>
                        </div>
                      </div>

                      <p className="text-xs leading-relaxed text-[#3B3730]">{iss.message}</p>
                      <div className="rounded-lg bg-[#EEF0FC]/55 px-2.5 py-1.5 text-[11.5px] text-[#353399]">
                        方案：{choice === "alt" && iss.alt ? iss.alt : iss.proposal}
                      </div>
                    </div>
                  );
                })}

                <Button className="w-full" onClick={submitReviewAndAdvance}>
                  <CheckCircle2 className="h-4 w-4" />
                  批量提交本章审校决议并推进至状态回灌
                </Button>
              </div>
            ) : (
              <div className="space-y-3">
                <div className="rounded-xl bg-[#E6F2EA]/50 border border-[#225B3A]/15 p-3.5 text-xs text-[#225B3A]">
                  本章正文阻塞冲突已清零。抽取器共提取出{" "}
                  <strong>{activeExtraction?.deltas.length || 0}</strong> 条状态增量（含{" "}
                  {activeExtraction?.deltas
                    .slice(0, 3)
                    .map((d) => entityLabel(entities, d.entity))
                    .join("、")}{" "}
                  等实体变更）与 <strong>{activeExtraction?.threads.length || 0}</strong> 条伏笔推进。
                </div>
                {!canonCommittedChs.includes(activeCh) ? (
                  <Button className="w-full" onClick={commitCanonWriteback}>
                    <DatabaseZap className="h-4 w-4" />
                    一键确认定稿并将增量重放写入 Knowledge 设定库
                  </Button>
                ) : (
                  <Button className="w-full" variant="sage" onClick={startNextChapter}>
                    开启第 {activeCh + 1} 章规划与写作
                    <ArrowRight className="h-4 w-4" />
                  </Button>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
