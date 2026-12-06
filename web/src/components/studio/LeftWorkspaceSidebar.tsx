"use client";

import React, { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Inbox,
  Library,
  ScrollText,
  Sparkles,
  Compass,
  Feather,
  AlertCircle,
  CheckCircle2,
  Clock,
  GitPullRequest,
  Layers,
} from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";
import { GATE_LABEL, stageFromMachine } from "@/lib/liveMapper";
import { bookLabel, isPrequel } from "./SeriesView";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export function LeftWorkspaceSidebar() {
  const {
    chapters,
    activeCh,
    selectChapter,
    centerView,
    setCenterView,
    setWorkspaceMode,
    setRightTab,
    setPipelineStage,
    activeIssues,
    canonCommittedChs,
    gateMode,
    pipelineStage,
    entities,
    threads,
    facts,
    bibleApproved,
    outlineApproved,
    styleProfile,
    copilotMessages,
    onboardInfo,
    nChapters,
    bible,
    dataSourceMode,
    liveSnapshot,
  } = useStudioStore();
  const live = dataSourceMode === "live";

  const [inboxOpen, setInboxOpen] = useState(true);
  const [collapsedActs, setCollapsedActs] = useState<Record<string, boolean>>({
    "第三幕·霜河渡": true,
    "第四幕·收名": true,
    "第五幕·剑冢": false,
  });

  // Group chapters by Act (`第一幕·逐出` .. `第五幕·剑冢`)
  const actGroups = useMemo(() => {
    const groups: Array<{ act: string; list: typeof chapters }> = [];
    // Live 多部 / 分卷（D42）：按「部 → 卷」分组，部按故事时间线排（后写的前传排在前面）。
    // 单部单卷的书沿用粗纲里的「幕」分组，和离线演示一致
    const books = live ? liveSnapshot?.books ?? [] : [];
    if (books.length > 1 || books.some((b) => b.volumes.length > 1)) {
      const multi = books.length > 1;
      for (const b of books) {
        for (const v of b.volumes) {
          const list = chapters.filter((c) => c.volume_id === v.id);
          if (!list.length) continue;
          const bookPart = multi ? `《${bookLabel(b)}》${isPrequel(b, books) ? "（前传）" : ""}` : "";
          const volPart = b.volumes.length > 1 ? `第${v.seq}卷${v.title ? `·${v.title}` : ""}` : "";
          groups.push({ act: [bookPart, volPart].filter(Boolean).join(" "), list });
        }
      }
      const placed = new Set(groups.flatMap((g) => g.list.map((c) => c.ch)));
      const rest = chapters.filter((c) => !placed.has(c.ch));
      if (rest.length) groups.push({ act: "未分卷", list: rest });
      return groups;
    }
    const seen = new Map<string, typeof chapters>();
    for (const ch of chapters) {
      const actName = ch.act || "正文卷";
      if (!seen.has(actName)) {
        const arr: typeof chapters = [];
        seen.set(actName, arr);
        groups.push({ act: actName, list: arr });
      }
      seen.get(actName)!.push(ch);
    }
    return groups;
  }, [chapters, live, liveSnapshot]);

  // Dynamic Inbox Approval Items aligned with backend waiting gates
  const inboxItems = useMemo(() => {
    const items: Array<{
      id: string;
      title: string;
      sub: string;
      badge: string;
      tone: "amber" | "indigo" | "sage";
      onClick: () => void;
    }> = [];

    const routerItems = () =>
      copilotMessages
        .filter((m) => m.taskProposal?.status === "proposed")
        .map((m) => ({
          id: `task-${m.taskProposal!.id}`,
          title: `Router 待确认任务 #${m.taskProposal!.id}`,
          sub: m.taskProposal!.intent,
          badge: "预览待批",
          tone: "indigo" as const,
          onClick: () => setRightTab("copilot"),
        }));

    // Live：待办只看状态机此刻停在哪个审批点（后端同一时间只会停在一处），不再从本地视图状态推断——
    // 以前按「当前章没回灌」「没有阻塞问题」拼条目，真模型实测时一开写就冒出「状态回灌确认」这种不存在的待办
    if (live && liveSnapshot) {
      const m = liveSnapshot.machine;
      const meta = chapters.find((c) => c.ch === m.ch);
      const title = meta?.title ? `《${meta.title}》` : "";
      const activeBook = liveSnapshot.books.find((b) => b.active);
      const openSeries = () => {
        setWorkspaceMode("director");
        setCenterView("series");
      };
      // 章节元数据的 open_issues 按定稿指针算，状态机停在的新版本可能还不是它；正在看这一章时直接数已加载的问题单
      const humanOpen =
        activeCh === m.ch
          ? activeIssues.filter((i) => i.status === "open" && i.action !== "drop" && i.action !== "none").length
          : meta?.open_issues || 0;
      const goMachineCh = () => {
        if (activeCh !== m.ch) {
          selectChapter(m.ch);   // Live 下切章会按状态机定好阶段和视图
        } else {
          setWorkspaceMode("writer");
          setCenterView("chapter");
          setPipelineStage(stageFromMachine(m.state));
        }
        setRightTab("artifacts");
      };
      const gateItem: Record<string, Omit<(typeof items)[number], "id"> | undefined> = {
        AWAIT_BIBLE: {
          title: "世界圣经待批准",
          sub: "AWAIT_BIBLE · 确认实体与境界规则",
          badge: "开书关卡",
          tone: "amber",
          onClick: () => {
            setWorkspaceMode("director");
            setCenterView("bible");
          },
        },
        AWAIT_OUTLINE: {
          // 新开的一部也停在这里：说清是哪一部、哪几章，以及一起审批的引入名单
          title: activeBook?.outline ? `《${bookLabel(activeBook)}》粗纲待批准` : "全书粗纲待批准",
          sub: activeBook?.outline
            ? `第 ${activeBook.first_ch}–${activeBook.last_ch} 章 · 引入配角 ${activeBook.outline.cast_import.length} 人`
            : `AWAIT_OUTLINE · 共 ${chapters.length} 章粗纲规划`,
          badge: "开书关卡",
          tone: "amber",
          onClick: () => {
            setWorkspaceMode("director");
            setCenterView("outline");
          },
        },
        AWAIT_ONBOARD: {
          title: "续写接管审阅报告待确认",
          sub: "AWAIT_ONBOARD · 确认导入结果后开始续写",
          badge: "接管门禁",
          tone: "amber",
          onClick: () => setCenterView("onboard"),
        },
        AWAIT_PLAN: {
          title: `第 ${m.ch} 章细纲待批准`,
          sub: `${title}${meta?.plan ? ` · ${meta.plan.beats.length} 个节拍` : ""}`,
          badge: "规划",
          tone: "indigo",
          onClick: goMachineCh,
        },
        AWAIT_HUMAN: {
          title: `第 ${m.ch} 章审校待拍板`,
          sub: m.note || `${title} · Editor 判需作者决定`,
          badge: humanOpen ? `${humanOpen} 待审` : "审校",
          tone: "amber",
          onClick: goMachineCh,
        },
        AWAIT_CANON: {
          title: `第 ${m.ch} 章回灌待核准`,
          sub: `${title} · 定稿增量已抽取，勾选后入库`,
          badge: "回灌",
          tone: "sage",
          onClick: goMachineCh,
        },
      };
      const g = gateItem[m.state];
      if (g) items.push({ id: `gate-${m.state}-${m.ch}`, ...g });
      // 一部写完（DONE）：部末没收的线索要先处理（D41），处理完就可以新开一部
      if (m.state === "DONE" && activeBook) {
        const n = activeBook.open_threads.length;
        items.push({
          id: `book-end-${activeBook.id}`,
          title: n ? `《${bookLabel(activeBook)}》部末 ${n} 条线索待处理` : `《${bookLabel(activeBook)}》已写完`,
          sub: n ? "每条收掉或升级成跨部线索，之后才能新开一部" : "可以在连载管理里新开一部",
          badge: n ? "部末" : "新开一部",
          tone: n ? "amber" : "sage",
          onClick: openSeries,
        });
      }
      // 自动值守放行、还没人补审的已定稿章（D34）：不阻塞写作，但切回人机协作时要让作者知道哪些章没人看过
      const unreviewed = chapters.filter((c) => c.final && c.auto_gates?.length);
      if (unreviewed.length) {
        items.push({
          id: "post-review",
          title: `${unreviewed.length} 章自动定稿待补审`,
          sub: `第 ${unreviewed.slice(0, 6).map((c) => c.ch).join("、")}${unreviewed.length > 6 ? " …" : ""} 章 · 不阻塞后续写作`,
          badge: "补审",
          tone: "sage",
          onClick: () => selectChapter(unreviewed[0].ch),
        });
      }
      items.push(...routerItems());
      return items;
    }

    if (onboardInfo && !onboardInfo.approved) {
      items.push({
        id: "await-onboard",
        title: "续写接管审阅报告待确认",
        sub: `已导入前 ${onboardInfo.writtenCh} 章 → 准备续写第 ${onboardInfo.startCh} 章`,
        badge: "接管门禁",
        tone: "amber",
        onClick: () => setCenterView("onboard"),
      });
    }

    if (!bibleApproved) {
      items.push({
        id: "await-bible",
        title: "世界圣经待批准",
        sub: "AWAIT_BIBLE · 确认实体与境界规则",
        badge: "开书关卡",
        tone: "amber",
        onClick: () => {
          setWorkspaceMode("director");
          setCenterView("bible");
        },
      });
    }
    if (!outlineApproved) {
      items.push({
        id: "await-outline",
        title: "全书粗纲待批准",
        sub: `AWAIT_OUTLINE · 共 ${chapters.length} 章粗纲规划`,
        badge: "开书关卡",
        tone: "amber",
        onClick: () => {
          setWorkspaceMode("director");
          setCenterView("outline");
        },
      });
    }

    const activeMeta = chapters.find((c) => c.ch === activeCh);
    if (gateMode === "gated" && activeMeta && !activeMeta.plan_approved && !canonCommittedChs.includes(activeCh)) {
      items.push({
        id: `plan-${activeCh}`,
        title: `第 ${activeCh} 章细纲待批注放行`,
        sub: `《${activeMeta.title}》 · ${activeMeta.plan?.beats.length || 0} 个节拍`,
        badge: "规划",
        tone: "indigo",
        onClick: () => {
          setCenterView("chapter");
          setPipelineStage("plan");
          setRightTab("artifacts");
        },
      });
    }

    const openBlk = activeIssues.filter(
      (i) => i.status === "open" && i.action !== "drop" && i.action !== "none"
    );
    if (openBlk.length > 0) {
      items.push({
        id: `review-${activeCh}`,
        title: `第 ${activeCh} 章审校冲突待拍板`,
        sub: `含高危设定/时间冲突，共 ${openBlk.length} 条待决`,
        badge: `${openBlk.length} 待审`,
        tone: "amber",
        onClick: () => {
          setCenterView("chapter");
          setPipelineStage("review");
          setRightTab("artifacts");
        },
      });
    }

    if (!canonCommittedChs.includes(activeCh) && (pipelineStage === "canon" || openBlk.length === 0)) {
      items.push({
        id: `canon-${activeCh}`,
        title: `第 ${activeCh} 章状态回灌确认`,
        sub: "定稿增量抽取完毕，待勾选入库",
        badge: "回灌",
        tone: "sage",
        onClick: () => {
          setCenterView("chapter");
          setPipelineStage("canon");
          setRightTab("artifacts");
        },
      });
    }

    items.push(...routerItems());

    return items;
  }, [
    live,
    liveSnapshot,
    selectChapter,
    bibleApproved,
    outlineApproved,
    onboardInfo,
    chapters,
    activeCh,
    gateMode,
    canonCommittedChs,
    activeIssues,
    pipelineStage,
    copilotMessages,
    setWorkspaceMode,
    setCenterView,
    setPipelineStage,
    setRightTab,
  ]);

  const proposedEntityCount = entities.filter((e) => e.status === "proposed").length;

  return (
    <aside className="flex h-full flex-col justify-between bg-[#F7F6F3] px-2.5 py-2 select-none overflow-hidden">
      {/* Top + Middle Scrollable Area */}
      <div className="flex-1 space-y-2.5 overflow-y-auto pr-0.5">
        {/* Global Planning Nodes Card */}
        <div className="rounded-2xl border border-black/[0.06] bg-white p-2 shadow-[0_1px_3px_rgba(38,35,30,0.03)]">
          <div className="mb-1 flex items-center justify-between px-2">
            <span className="text-[10.5px] font-semibold tracking-wider text-[#8E887E] uppercase">
              全书策划 · 架构锚点
            </span>
          </div>
          <div className="space-y-0.5">
            {onboardInfo && (
              <button
                onClick={() => setCenterView("onboard")}
                className={cn(
                  "flex w-full items-center justify-between gap-1 rounded-xl px-2.5 py-1.5 text-xs transition-colors cursor-pointer",
                  centerView === "onboard"
                    ? "bg-[#FEF5E7] text-[#9A5B13] font-semibold"
                    : "text-[#9A5B13] hover:bg-[#FEF5E7]/60"
                )}
              >
                <span className="inline-flex items-center gap-2 truncate">
                  <GitPullRequest className="h-3.5 w-3.5 shrink-0 text-[#D97706]" />
                  <span className="truncate">续写接管审阅台</span>
                </span>
                <span className="shrink-0 whitespace-nowrap text-[10px] font-mono">
                  {onboardInfo.approved ? "已接管" : "待确认"}
                </span>
              </button>
            )}
            <button
              onClick={() => {
                setWorkspaceMode("director");
                setCenterView("bible");
              }}
              className={cn(
                "flex w-full items-center justify-between rounded-xl px-2.5 py-1.5 text-xs transition-colors cursor-pointer",
                centerView === "bible"
                  ? "bg-[#EEF0FC] text-[#4745B3] font-medium"
                  : "text-[#3B3730] hover:bg-[#F7F6F3]"
              )}
            >
              <span className="inline-flex items-center gap-2 truncate">
                <Sparkles className="h-3.5 w-3.5 shrink-0 text-[#5654C7]" />
                <span className="truncate">世界圣经</span>
              </span>
              <span className="shrink-0 whitespace-nowrap text-[10.5px] text-[#8E887E]">
                {bibleApproved || entities.length
                  ? `${entities.length} 实体`
                  : bible?.entities?.length
                  ? `${bible.entities.length} 实体 · 待批`
                  : "待生成"}
              </span>
            </button>

            <button
              onClick={() => {
                setWorkspaceMode("director");
                setCenterView("outline");
              }}
              className={cn(
                "flex w-full items-center justify-between gap-1 rounded-xl px-2.5 py-1.5 text-xs transition-colors cursor-pointer",
                centerView === "outline"
                  ? "bg-[#EEF0FC] text-[#4745B3] font-medium"
                  : "text-[#3B3730] hover:bg-[#F7F6F3]"
              )}
            >
              <span className="inline-flex items-center gap-2 truncate">
                <Compass className="h-3.5 w-3.5 shrink-0 text-[#5654C7]" />
                <span className="truncate">全书章节粗纲</span>
              </span>
              <span className="shrink-0 whitespace-nowrap text-[10.5px] text-[#8E887E]">{chapters.length} 章</span>
            </button>

            <button
              onClick={() => {
                setWorkspaceMode("director");
                setCenterView("style");
              }}
              className={cn(
                "flex w-full items-center justify-between gap-1 rounded-xl px-2.5 py-1.5 text-xs transition-colors cursor-pointer",
                centerView === "style"
                  ? "bg-[#EEF0FC] text-[#4745B3] font-medium"
                  : "text-[#3B3730] hover:bg-[#F7F6F3]"
              )}
            >
              <span className="inline-flex items-center gap-2 truncate">
                <Feather className="h-3.5 w-3.5 shrink-0 text-[#5654C7]" />
                <span className="truncate">文风工坊 · 资产库</span>
              </span>
              <span className="shrink-0 whitespace-nowrap text-[10.5px] text-[#8E887E]">
                {styleProfile.assetName ? styleProfile.assetName.split("·")[0].trim().slice(0, 6) : "本书档案"}
              </span>
            </button>

            {live && liveSnapshot && (
              <button
                onClick={() => {
                  setWorkspaceMode("director");
                  setCenterView("series");
                }}
                className={cn(
                  "flex w-full items-center justify-between gap-1 rounded-xl px-2.5 py-1.5 text-xs transition-colors cursor-pointer",
                  centerView === "series"
                    ? "bg-[#EEF0FC] text-[#4745B3] font-medium"
                    : "text-[#3B3730] hover:bg-[#F7F6F3]"
                )}
              >
                <span className="inline-flex items-center gap-2 truncate">
                  <Layers className="h-3.5 w-3.5 shrink-0 text-[#5654C7]" />
                  <span className="truncate">连载管理 · 部与卷</span>
                </span>
                <span className="shrink-0 whitespace-nowrap text-[10.5px] text-[#8E887E]">
                  {liveSnapshot.books.length} 部
                </span>
              </button>
            )}
          </div>
        </div>

        {/* Collapsible Inbox Approval Card */}
        <div className="rounded-2xl border border-black/[0.06] bg-white p-2 shadow-[0_1px_3px_rgba(38,35,30,0.03)]">
          <button
            onClick={() => setInboxOpen((v) => !v)}
            className="flex w-full items-center justify-between gap-1 whitespace-nowrap rounded-lg px-2 py-1 text-xs font-semibold text-[#3B3730] hover:bg-[#F7F6F3] cursor-pointer"
          >
            <span className="inline-flex items-center gap-1.5 truncate">
              <Inbox className="h-3.5 w-3.5 shrink-0 text-[#5654C7]" />
              <span className="truncate">Inbox 待审批</span>
            </span>
            <span className="inline-flex items-center gap-1">
              {inboxItems.length > 0 && (
                <Badge variant="amber" className="px-1.5 py-0 text-[10px]">
                  {inboxItems.length}
                </Badge>
              )}
              {inboxOpen ? (
                <ChevronDown className="h-3.5 w-3.5 text-[#8E887E]" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5 text-[#8E887E]" />
              )}
            </span>
          </button>

          {inboxOpen && (
            <div className="mt-1.5 space-y-1">
              {inboxItems.length === 0 ? (
                <div className="flex items-center gap-1.5 rounded-xl bg-[#F7F6F3]/80 px-2.5 py-2 text-[11px] text-[#7A746B]">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#225B3A]" />
                  <span>当前无阻塞审批，流水线畅通</span>
                </div>
              ) : (
                inboxItems.map((item) => (
                  <button
                    key={item.id}
                    onClick={item.onClick}
                    className="group flex w-full flex-col gap-0.5 rounded-xl border border-black/[0.05] bg-[#FCFBF9] px-2.5 py-2 text-left transition-all hover:border-[#5654C7]/30 hover:bg-[#EEF0FC]/35 cursor-pointer"
                  >
                    <div className="flex w-full items-center justify-between gap-1">
                      <span className="truncate text-xs font-medium text-[#26231E] group-hover:text-[#4745B3]">
                        {item.title}
                      </span>
                      <Badge
                        variant={
                          item.tone === "amber"
                            ? "amber"
                            : item.tone === "sage"
                            ? "sage"
                            : "default"
                        }
                        className="shrink-0 px-1.5 py-0 text-[10px]"
                      >
                        {item.badge}
                      </Badge>
                    </div>
                    <span className="truncate text-[11px] text-[#7A746B]">{item.sub}</span>
                  </button>
                ))
              )}
            </div>
          )}
        </div>

        {/* Volume / Act & Chapter Tree */}
        <div className="rounded-2xl border border-black/[0.06] bg-white p-2 shadow-[0_1px_3px_rgba(38,35,30,0.03)]">
          <div className="mb-1.5 flex items-center justify-between px-2">
            <span className="inline-flex items-center gap-1.5 text-[10.5px] font-semibold tracking-wider text-[#8E887E] uppercase">
              <ScrollText className="h-3 w-3" />
              <span>卷章目录 · 进度圆点</span>
            </span>
            <span className="text-[10.5px] font-mono text-[#8E887E]">
              {canonCommittedChs.length}/{nChapters} 定稿
            </span>
          </div>

          <div className="space-y-1">
            {actGroups.map(({ act, list }) => {
              const isCollapsed = Boolean(collapsedActs[act]);
              const doneInAct = list.filter((c) => canonCommittedChs.includes(c.ch) || c.final).length;

              return (
                <div key={act} className="space-y-0.5">
                  <button
                    onClick={() =>
                      setCollapsedActs((prev) => ({ ...prev, [act]: !prev[act] }))
                    }
                    className="flex w-full items-center justify-between rounded-lg px-2 py-1 text-[11.5px] font-medium text-[#5C574F] hover:bg-[#F7F6F3] cursor-pointer"
                  >
                    <span className="inline-flex items-center gap-1 truncate">
                      {isCollapsed ? (
                        <ChevronRight className="h-3 w-3 shrink-0 text-[#8E887E]" />
                      ) : (
                        <ChevronDown className="h-3 w-3 shrink-0 text-[#8E887E]" />
                      )}
                      <span className="truncate">{act}</span>
                    </span>
                    <span className="text-[10px] font-mono text-[#9A9489]">
                      {doneInAct}/{list.length}
                    </span>
                  </button>

                  {!isCollapsed && (
                    <div className="space-y-0.5 pl-2">
                      {list.map((ch) => {
                        const isSelected = centerView === "chapter" && activeCh === ch.ch;
                        const isFinal = canonCommittedChs.includes(ch.ch) || ch.final;
                        const isInFlight = ch.ch === activeCh && !isFinal;
                        const autoGates = isFinal ? ch.auto_gates || [] : [];
                        const hasOpenIssue =
                          ch.ch === activeCh &&
                          activeIssues.some(
                            (i) => i.status === "open" && i.action !== "drop" && i.action !== "none"
                          );

                        // Pipeline progress dot semantics
                        const dotClass = isFinal
                          ? "bg-[#388E5A]" // Finalized & extracted into Canon
                          : hasOpenIssue
                          ? "bg-[#D97706] ring-3 ring-[#FEF5E7]" // Awaiting human review
                          : isInFlight
                          ? "bg-[#5654C7] ring-3 ring-[#EEF0FC]" // Planning / Drafting
                          : "bg-[#D5CFC4]"; // Planned in outline

                        return (
                          <button
                            key={ch.ch}
                            onClick={() => selectChapter(ch.ch)}
                            className={cn(
                              "group flex w-full items-center justify-between gap-1.5 rounded-xl px-2.5 py-1.5 text-left text-xs transition-all cursor-pointer",
                              isSelected
                                ? "bg-[#EEF0FC] text-[#353399] font-medium"
                                : "text-[#3B3730] hover:bg-[#F7F6F3]"
                            )}
                          >
                            <div className="flex min-w-0 items-center gap-2">
                              <span className={cn("h-2 w-2 shrink-0 rounded-full", dotClass)} />
                              <span className="truncate">
                                <span className="mr-1 font-mono text-[11px] opacity-65">
                                  {String(ch.ch).padStart(2, "0")}
                                </span>
                                {ch.title}
                              </span>
                            </div>

                            {hasOpenIssue ? (
                              <AlertCircle className="h-3.5 w-3.5 shrink-0 text-[#D97706]" />
                            ) : isInFlight ? (
                              <Clock className="h-3 w-3 shrink-0 text-[#5654C7]" />
                            ) : autoGates.length ? (
                              <span
                                title={`自动定稿：${autoGates.map((g) => GATE_LABEL[g] || g).join("、")}由自动值守放行，待补审`}
                                className="shrink-0 rounded border border-[#9A5B13]/20 bg-[#FEF5E7] px-1 text-[10px] text-[#9A5B13]"
                              >
                                自动
                              </span>
                            ) : null}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Bottom Fixed Knowledge Base Entry Card */}
      <div className="mt-2 pt-1.5 border-t border-black/[0.05]">
        <button
          onClick={() => setCenterView(centerView === "knowledge" ? "chapter" : "knowledge")}
          className={cn(
            "group flex w-full flex-col gap-1.5 rounded-2xl border p-3 text-left transition-all cursor-pointer",
            centerView === "knowledge"
              ? "border-[#5654C7]/35 bg-[#EEF0FC] shadow-xs"
              : "border-black/[0.07] bg-white shadow-[0_2px_8px_rgba(38,35,30,0.04)] hover:border-[#5654C7]/25 hover:bg-[#FCFBF9]"
          )}
        >
          <div className="flex w-full items-center justify-between gap-1 whitespace-nowrap">
            <span className="inline-flex items-center gap-2 truncate text-xs font-semibold text-[#26231E]">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-[#5654C7]/10 text-[#5654C7]">
                <Library className="h-3.5 w-3.5" />
              </span>
              <span className="truncate">Knowledge 设定库</span>
            </span>
            <Badge variant={centerView === "knowledge" ? "default" : "neutral"} className="shrink-0 whitespace-nowrap">
              {centerView === "knowledge" ? "返回" : "时态库"}
            </Badge>
          </div>

          <div className="flex items-center justify-between text-[11px] text-[#6E685F] pl-0.5">
            <span>{entities.filter((e) => e.status === "active").length} 正式实体 · {threads.length} 伏笔</span>
            {proposedEntityCount > 0 && (
              <span className="inline-flex items-center gap-0.5 text-[#5654C7] font-medium">
                <GitPullRequest className="h-3 w-3" />
                {proposedEntityCount} 提议
              </span>
            )}
          </div>
          <div className="text-[10.5px] font-mono text-[#8E887E] pl-0.5">
            生效时态事实 {facts.length} 条 · 支持按章重放演化
          </div>
        </button>
      </div>
    </aside>
  );
}
