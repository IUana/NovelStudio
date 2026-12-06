"use client";

import React, { useMemo, useState } from "react";
import {
  CheckCircle2,
  Lock,
  Sparkles,
  Feather,
  Compass,
  GitBranch,
  Send,
  Quote,
  ArrowRight,
  BookOpenCheck,
} from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";
import { entityLabel, getStateAfter, getThreadStatuses } from "@/lib/canonEngine";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { BookApprovalTrail } from "./ApprovalTrail";

const QUICK_ONBOARD_FEEDBACKS = [
  "把角色说话口吻再收冷硬一点，禁用一切现代口头禅",
  "给主角补充一条左手旧伤在雨夜会影响握刀的设定",
  "后续续写前两章加快节奏，让幕后黑手提前露出一丝马脚",
];

export function OnboardTakeoverHub() {
  const {
    bookTitle,
    onboardInfo,
    bible,
    styleProfile,
    outline,
    entities,
    facts,
    threads,
    threadEvents,
    chapters,
    reviseOnboardPlan,
    approveOnboardAndStart,
    selectChapter,
    exportCurrentBookStyleToLibrary,
    chapterSeq,
    dataSourceMode,
    liveSnapshot,
    liveRunner,
    liveBusy,
  } = useStudioStore();

  const [feedback, setFeedback] = useState("");

  const K = onboardInfo?.writtenCh ?? 0;
  const startCh = onboardInfo?.startCh ?? 1;
  const totalCh = onboardInfo?.nChapters ?? outline.chapters.length;

  const cutoffFacts = useMemo(
    () => (K > 0 ? getStateAfter(facts, K, undefined, chapterSeq) : facts),
    [facts, K, chapterSeq]
  );

  const openThreads = useMemo(
    () =>
      getThreadStatuses(threads, threadEvents, K, chapterSeq).filter((t) => t.resolved === null),
    [threads, threadEvents, K, chapterSeq]
  );

  const recentImportedChs = useMemo(
    () => chapters.filter((c) => c.ch <= K).slice(-2),
    [chapters, K]
  );

  const futureOutlineChs = useMemo(
    () => outline.chapters.filter((c) => c.ch >= startCh),
    [outline.chapters, startCh]
  );

  const modeLabel =
    onboardInfo?.mode === "manuscript+outline"
      ? "残稿 + 原提纲融合续写（冲突以已写正文为准）"
      : onboardInfo?.mode === "outline"
      ? "按提纲手稿重构思开书"
      : "未完残稿续写";

  const updatedTargets = onboardInfo?.lastUpdatedTargets || [];

  // Live：导入流水线跑完、状态机停在 AWAIT_ONBOARD 才能修订或确认；其余时候按钮禁用并说明原因
  const live = dataSourceMode === "live";
  const liveState = liveSnapshot?.machine.state;
  const blockedReason = !live
    ? null
    : onboardInfo?.approved
    ? "已确认接管，续写已经开始"
    : liveRunner.running
    ? `后端正在处理：${liveRunner.stage || "导入流水线"}，跑完会停在这里等你确认`
    : liveBusy
    ? `正在请求后端：${liveBusy}…`
    : liveState !== "AWAIT_ONBOARD"
    ? `状态机现在是 ${liveState}，不在接管审阅点`
    : null;

  if (live && !onboardInfo) {
    return (
      <div className="flex h-full items-center justify-center bg-[#FCFBF9] p-8 text-sm text-[#7A746B]">
        {liveRunner.running
          ? `正在导入：${liveRunner.stage || "残稿 / 提纲导入流水线"}。跑完后这里会显示接管报告。`
          : "这个工程不是导入残稿 / 提纲建的，没有接管报告。"}
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col bg-[#FCFBF9] overflow-hidden select-text">
      {/* Top Sticky Takeover Banner */}
      <div className="shrink-0 border-b border-black/[0.06] bg-white/95 px-7 py-4 backdrop-blur-xs">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={onboardInfo?.approved ? "sage" : "amber"}>
                {onboardInfo?.approved ? "已确认接管" : "AWAIT_ONBOARD · 续写接管审阅"}
              </Badge>
              <Badge variant="default">{modeLabel}</Badge>
              {K > 0 && (
                <span className="inline-flex items-center gap-1 rounded-full bg-[#F2EFE9] px-2.5 py-0.5 text-[11px] font-medium text-[#5C574F]">
                  <Lock className="h-3 w-3 text-[#225B3A]" />
                  已锁定原稿：第 1–{K} 章（只读保护）
                </span>
              )}
            </div>
            <h1 className="font-serif text-xl font-bold text-[#26231E]">
              《{bookTitle}》续写/重构思接管报告 · 即将执笔第 {startCh}–{totalCh} 章
            </h1>
            <BookApprovalTrail gates={["onboard"]} />
            {blockedReason && <div className="text-[11.5px] text-[#9A5B13]">{blockedReason}</div>}
          </div>

          <Button size="lg" onClick={approveOnboardAndStart} disabled={!!blockedReason} title={blockedReason || undefined}>
            <BookOpenCheck className="h-4 w-4" />
            确认接管报告，开启第 {startCh} 章规划与续写
            <ArrowRight className="h-4 w-4" />
          </Button>
        </div>
      </div>

      {/* Main Scrollable 3-Pillar Report */}
      <div className="flex-1 overflow-y-auto px-7 py-6">
        <div className="mx-auto max-w-5xl space-y-6 pb-8">
          {/* Pillar 1 & Pillar 2 Side-by-Side */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            {/* Pillar 1: Bible & Chapter-K Cutoff State Snapshot */}
            <section
              className={cn(
                "lg:col-span-6 rounded-2xl border bg-white p-5 shadow-2xs space-y-3.5 transition-all",
                updatedTargets.includes("bible")
                  ? "border-[#5654C7] ring-2 ring-[#5654C7]/15"
                  : "border-black/[0.07]"
              )}
            >
              <div className="flex items-center justify-between">
                <h2 className="inline-flex items-center gap-2 font-serif text-base font-bold text-[#26231E]">
                  <Sparkles className="h-4 w-4 text-[#5654C7]" />
                  <span>一、反推设定集与第 {K} 章断点快照</span>
                </h2>
                {updatedTargets.includes("bible") && (
                  <Badge variant="default">刚刚已按意见更新</Badge>
                )}
              </div>

              <p className="text-xs leading-relaxed text-[#4A453E] bg-[#FAF9F6] rounded-xl p-3 border border-black/[0.04]">
                <strong className="text-[#26231E]">核心前提：</strong>
                {bible.premise}
              </p>

              <div className="space-y-1.5">
                <div className="text-[11px] font-semibold text-[#7A746B] uppercase tracking-wider">
                  {K > 0 ? `截至第 ${K} 章末角色/世界生效状态（续写硬约束）` : "开篇初始状态"}
                </div>
                <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                  {cutoffFacts.map((f) => (
                    <div
                      key={f.id}
                      className="rounded-xl border border-black/[0.05] bg-[#FCFBF9] px-3 py-2 text-xs"
                    >
                      <div className="font-medium text-[#26231E]">
                        <span className="font-mono text-[10.5px] text-[#5654C7]">#{f.id}</span>{" "}
                        {entityLabel(entities, f.entity)} ·{" "}
                        {f.key ? `${f.slot}[${entityLabel(entities, f.key)}]` : f.slot} ={" "}
                        <span className="text-[#353399]">
                          {f.slot === "位置" ? entityLabel(entities, f.value) : f.value}
                        </span>
                      </div>
                      {f.quote && (
                        <div className="mt-0.5 text-[10.5px] text-[#8E887E] italic">
                          原稿出处（第{f.source_ch}章）：「{f.quote}」
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5 border-t border-black/[0.05] pt-2.5">
                <div className="text-[11px] font-semibold text-[#7A746B]">
                  待续写推进 / 回收的未结伏笔（{openThreads.length} 条）
                </div>
                {openThreads.map((t) => (
                  <div
                    key={t.id}
                    className="flex items-center justify-between gap-2 rounded-lg bg-[#EEF0FC]/45 px-2.5 py-1.5 text-xs"
                  >
                    <span className="inline-flex items-center gap-1.5 truncate text-[#26231E]">
                      <GitBranch className="h-3 w-3 shrink-0 text-[#5654C7]" />
                      <span className="truncate">{t.title}</span>
                    </span>
                    <span className="shrink-0 font-mono text-[10.5px] text-[#5654C7]">
                      {t.planted ? `第${t.planted}章已埋` : "待埋"} → 第{t.payoff_ch}章收
                    </span>
                  </div>
                ))}
              </div>
            </section>

            {/* Pillar 2: Distilled Literary Voice & Character Voice Cards */}
            <section
              className={cn(
                "lg:col-span-6 rounded-2xl border bg-white p-5 shadow-2xs space-y-3.5 transition-all",
                updatedTargets.includes("style")
                  ? "border-[#5654C7] ring-2 ring-[#5654C7]/15"
                  : "border-black/[0.07]"
              )}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="inline-flex items-center gap-2 font-serif text-base font-bold text-[#26231E]">
                  <Feather className="h-4 w-4 text-[#5654C7]" />
                  <span>二、文风统计、章法与角色口吻蒸馏</span>
                </h2>
                <div className="flex items-center gap-1.5">
                  {styleProfile.assetName && (
                    <Badge variant="sage">{styleProfile.assetName}</Badge>
                  )}
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => exportCurrentBookStyleToLibrary()}
                    className="h-7 px-2.5 text-[11px]"
                  >
                    沉淀入全局文风库
                  </Button>
                  {updatedTargets.includes("style") && (
                    <Badge variant="default">刚刚已按意见更新</Badge>
                  )}
                </div>
              </div>

              {/* Statistical Hard Metrics */}
              <div className="grid grid-cols-3 gap-2">
                <div className="rounded-xl bg-[#FAF9F6] p-2.5 border border-black/[0.04]">
                  <div className="text-[10.5px] text-[#8E887E]">叙事视角与标点</div>
                  <div className="mt-0.5 text-xs font-semibold text-[#26231E]">
                    {styleProfile.pov.split("（")[0]} · {styleProfile.quoteStyle}
                  </div>
                </div>
                <div className="rounded-xl bg-[#FAF9F6] p-2.5 border border-black/[0.04]">
                  <div className="text-[10.5px] text-[#8E887E]">均段长 / 短段率</div>
                  <div className="mt-0.5 font-mono text-xs font-semibold text-[#26231E]">
                    {styleProfile.avgParaChars} 字 / {Math.round(styleProfile.shortParaRatio * 100)}%
                  </div>
                </div>
                <div className="rounded-xl bg-[#FAF9F6] p-2.5 border border-black/[0.04]">
                  <div className="text-[10.5px] text-[#8E887E]">对话段占比</div>
                  <div className="mt-0.5 font-mono text-xs font-semibold text-[#26231E]">
                    {Math.round(styleProfile.dialogueRatio * 100)}%
                  </div>
                </div>
              </div>

              <div className="space-y-1.5 text-xs text-[#4A453E]">
                <div>
                  <strong className="text-[#26231E]">叙述腔调：</strong>
                  {styleProfile.narrativeVoice}
                </div>
                <div className="flex flex-wrap items-center gap-1 pt-0.5">
                  <strong className="text-[#26231E]">禁用违和词：</strong>
                  {styleProfile.bannedWords.map((w) => (
                    <Badge key={w} variant="rose" className="text-[10px] py-0">
                      {w}
                    </Badge>
                  ))}
                </div>
              </div>

              {/* Character Voice Cards */}
              <div className="space-y-1.5 border-t border-black/[0.05] pt-2.5">
                <div className="text-[11px] font-semibold text-[#7A746B]">角色说话口吻卡</div>
                <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                  {styleProfile.characterVoices.map((cv) => (
                    <div
                      key={cv.entity}
                      className="rounded-xl border border-black/[0.05] bg-[#FCFBF9] p-2.5 text-xs"
                    >
                      <div className="font-semibold text-[#26231E]">{cv.name}</div>
                      <p className="mt-0.5 text-[11px] leading-snug text-[#5C574F]">{cv.voice}</p>
                    </div>
                  ))}
                </div>
              </div>

              {/* Picked Original Exemplars */}
              <div className="space-y-1.5 border-t border-black/[0.05] pt-2.5">
                <div className="text-[11px] font-semibold text-[#7A746B]">
                  精选原稿文风锚点（自动注入后续每章 Context Pack）
                </div>
                {styleProfile.exemplars.slice(0, 2).map((ex, i) => (
                  <div
                    key={i}
                    className="rounded-xl bg-[#FAF9F6] px-3 py-2 text-[11px] leading-relaxed text-[#5C574F] border border-black/[0.04]"
                  >
                    <span className="font-semibold text-[#5654C7]">
                      【{ex.kind}·第{ex.ch}章】
                    </span>
                    <Quote className="mx-1 inline h-2.5 w-2.5 text-[#9E988E]" />
                    {ex.text}
                  </div>
                ))}
              </div>
            </section>
          </div>

          {/* Pillar 3: Cutoff Bridge + Continuation Outline (K+1 .. N) */}
          <section
            className={cn(
              "rounded-2xl border bg-white p-5 shadow-2xs space-y-3.5 transition-all",
              updatedTargets.includes("outline")
                ? "border-[#5654C7] ring-2 ring-[#5654C7]/15"
                : "border-black/[0.07]"
            )}
          >
            <div className="flex items-center justify-between">
              <h2 className="inline-flex items-center gap-2 font-serif text-base font-bold text-[#26231E]">
                <Compass className="h-4 w-4 text-[#5654C7]" />
                <span>
                  三、前文原稿衔接 + 后续续写粗纲（第 {startCh}–{totalCh} 章，共 {futureOutlineChs.length} 章）
                </span>
              </h2>
              {updatedTargets.includes("outline") && (
                <Badge variant="default">刚刚已按意见更新</Badge>
              )}
            </div>

            {recentImportedChs.length > 0 && (
              <div className="rounded-xl border border-[#225B3A]/20 bg-[#E6F2EA]/40 p-3 space-y-1.5">
                <div className="text-[11px] font-semibold text-[#225B3A]">
                  已导入原稿末尾衔接（点击可随时查看原稿全文）：
                </div>
                {recentImportedChs.map((rc) => (
                  <div
                    key={rc.ch}
                    onClick={() => selectChapter(rc.ch)}
                    className="flex items-baseline justify-between gap-2 text-xs text-[#2B593F] hover:underline cursor-pointer"
                  >
                    <span>
                      <strong>第 {rc.ch} 章《{rc.title}》：</strong>
                      {rc.outline_summary}
                    </span>
                    <span className="shrink-0 font-mono text-[10.5px]">查看原稿 →</span>
                  </div>
                ))}
              </div>
            )}

            <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
              {futureOutlineChs.map((fc) => (
                <div
                  key={fc.ch}
                  className={cn(
                    "rounded-xl border p-3.5 text-xs space-y-1",
                    fc.ch === startCh
                      ? "border-[#5654C7]/35 bg-[#EEF0FC]/40"
                      : "border-black/[0.06] bg-[#FCFBF9]"
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-serif font-bold text-[#26231E]">
                      第 {fc.ch} 章 · 《{fc.title}》
                    </span>
                    <div className="flex items-center gap-1">
                      {fc.ch === startCh && <Badge variant="default">首章接力</Badge>}
                      {fc.act && <Badge variant="neutral">{fc.act.split("（")[0]}</Badge>}
                    </div>
                  </div>
                  <p className="leading-relaxed text-[#5C574F]">{fc.summary}</p>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>

      {/* Bottom Sticky Targeted Revision Input (`ONBOARD_ROUTE_SYSTEM`) */}
      <div className="shrink-0 border-t border-black/[0.07] bg-white px-7 py-3.5">
        <div className="mx-auto max-w-5xl space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#3B3730]">
              不满意某一部分？直接输入一句话意见，系统自动路由定向重修{" "}
              <code className="rounded bg-[#F2EFE9] px-1 font-mono text-[11px]">设定集 / 文风口吻 / 后续粗纲</code>
              （不动前 {K} 章原稿）：
            </span>
            <div className="flex flex-wrap gap-1.5">
              {QUICK_ONBOARD_FEEDBACKS.map((qf) => (
                <button
                  key={qf}
                  disabled={!!blockedReason}
                  onClick={() => reviseOnboardPlan(qf)}
                  className="rounded-full border border-black/[0.07] bg-[#FAF9F6] px-2.5 py-0.5 text-[11px] text-[#5C574F] hover:border-[#5654C7]/35 hover:text-[#4745B3] cursor-pointer"
                >
                  {qf.slice(0, 18)}…
                </button>
              ))}
            </div>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!feedback.trim()) return;
              reviseOnboardPlan(feedback);
              setFeedback("");
            }}
            className="flex flex-wrap items-center gap-2"
          >
            <input
              value={feedback}
              onChange={(e) => setFeedback(e.target.value)}
              placeholder="例如：改成第三人称叙事、给主角加一条伏笔，或调整第 5 章的剧情走向…"
              className="min-w-[200px] flex-1 rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 text-xs text-[#26231E] focus:border-[#5654C7] focus:outline-none"
            />
            <Button type="submit" variant="secondary" size="sm" className="shrink-0" disabled={!!blockedReason}>
              <Send className="h-3.5 w-3.5" />
              定向重修
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={approveOnboardAndStart}
              className="shrink-0"
              disabled={!!blockedReason}
              title={blockedReason || undefined}
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              确认接管，开启第 {startCh} 章
            </Button>
          </form>
        </div>
      </div>
    </div>
  );
}
