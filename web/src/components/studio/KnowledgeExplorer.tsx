"use client";

import React, { useMemo, useState } from "react";
import {
  Users,
  Landmark,
  MapPin,
  Sword,
  Sparkles,
  GitBranch,
  Scale,
  Clock,
  Search,
  Quote,
  ArrowLeft,
  CheckCircle2,
} from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";
import { entityLabel, getStateAfter, getThreadStatuses, isFactActiveAt } from "@/lib/canonEngine";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/primitives";
import { EntityKind } from "@/types/studio";
import { cn } from "@/lib/utils";

const KIND_TABS: Array<{
  id: "all" | EntityKind | "threads" | "rules";
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "character", label: "人物状态", icon: Users },
  { id: "faction", label: "宗门势力", icon: Landmark },
  { id: "threads", label: "伏笔追踪", icon: GitBranch },
  { id: "location", label: "北境舆图", icon: MapPin },
  { id: "item", label: "器物信物", icon: Sword },
  { id: "technique", label: "功法剑诀", icon: Sparkles },
  { id: "rules", label: "境界与铁律", icon: Scale },
];

const KIND_LABEL: Record<EntityKind, string> = {
  character: "人物",
  faction: "势力",
  location: "地点",
  item: "物品",
  technique: "功法",
};

export function KnowledgeExplorer() {
  const {
    entities,
    facts,
    threads,
    threadEvents,
    worldRules,
    canonCommittedChs,
    knowledgeSliderCh,
    chapterSeq,
    setKnowledgeSliderCh,
    knowledgeSelectedKind,
    setKnowledgeSelectedKind,
    selectedEntityId,
    setSelectedEntityId,
    setCenterView,
    selectChapter,
    pinEntity,
    pinnedEntityIds,
  } = useStudioStore();

  const [query, setQuery] = useState("");

  const maxUnlockedCh = useMemo(
    () => Math.max(5, ...(canonCommittedChs.length ? canonCommittedChs : [5])),
    [canonCommittedChs]
  );

  // Compute exact temporal state_after(knowledgeSliderCh)
  const factsAtCh = useMemo(
    () => getStateAfter(facts, knowledgeSliderCh, undefined, chapterSeq),
    [facts, knowledgeSliderCh, chapterSeq]
  );

  const threadStatuses = useMemo(
    () => getThreadStatuses(threads, threadEvents, knowledgeSliderCh, chapterSeq),
    [threads, threadEvents, knowledgeSliderCh, chapterSeq]
  );

  const filteredEntities = useMemo(() => {
    return entities.filter((e) => {
      if (
        knowledgeSelectedKind !== "all" &&
        knowledgeSelectedKind !== "threads" &&
        knowledgeSelectedKind !== "rules" &&
        e.kind !== knowledgeSelectedKind
      ) {
        return false;
      }
      if (e.first_ch > knowledgeSliderCh && e.status === "proposed") {
        // Still allow browsing proposed entities with subtle tag if no filter hides them
      }
      if (!query.trim()) return true;
      const q = query.trim().toLowerCase();
      return (
        e.name.toLowerCase().includes(q) ||
        e.id.toLowerCase().includes(q) ||
        e.aliases.some((a) => a.toLowerCase().includes(q))
      );
    });
  }, [entities, knowledgeSelectedKind, knowledgeSliderCh, query]);

  const selectedEntity = useMemo(
    () => entities.find((e) => e.id === selectedEntityId) || filteredEntities[0] || null,
    [entities, selectedEntityId, filteredEntities]
  );

  const selectedEntityTimeline = useMemo(() => {
    if (!selectedEntity) return [];
    return facts.filter((f) => f.entity === selectedEntity.id);
  }, [facts, selectedEntity]);

  const kindTab =
    knowledgeSelectedKind === "all" ? "character" : knowledgeSelectedKind;

  return (
    <div className="flex h-full flex-col bg-[#FCFBF9] overflow-hidden">
      {/* Top Header + Temporal Chapter Slider */}
      <div className="border-b border-black/[0.06] bg-white/85 px-6 py-4 backdrop-blur-xs">
        <div className="mx-auto flex max-w-5xl flex-col gap-3.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setCenterView("chapter")}
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                返回画布
              </Button>
              <div>
                <h1 className="font-serif text-lg font-semibold text-[#26231E]">
                  《逐霜》Canon 时态设定库
                </h1>
                <p className="text-xs text-[#7A746B]">
                  封闭槽位增量（deltas）重放 · 每一条人物状态与伤势持有物均可溯源至定稿原句
                </p>
              </div>
            </div>

            <div className="relative w-56">
              <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-[#8E887E]" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="检索姓名、别名或实体 id…"
                className="h-8 w-full rounded-xl border border-black/[0.09] bg-[#FAF9F6] pr-3 pl-8 text-xs text-[#26231E] placeholder:text-[#9E988E] focus:border-[#5654C7] focus:outline-none"
              />
            </div>
          </div>

          {/* Temporal Replay Slider (`state_after(ch)`) */}
          <div className="flex items-center gap-4 rounded-2xl border border-[#5654C7]/18 bg-[#EEF0FC]/55 px-4 py-2.5">
            <div className="flex items-center gap-2 shrink-0">
              <Clock className="h-4 w-4 text-[#5654C7]" />
              <span className="text-xs font-semibold text-[#353399]">
                时态快照切面：
              </span>
              <Badge variant="default" className="font-mono">
                {knowledgeSliderCh === 0
                  ? "第 0 章（开篇初始状态）"
                  : `第 ${knowledgeSliderCh} 章结束时`}
              </Badge>
            </div>

            <div className="flex-1 px-2">
              <Slider
                min={0}
                max={maxUnlockedCh}
                step={1}
                value={[Math.min(knowledgeSliderCh, maxUnlockedCh)]}
                onValueChange={([val]) => setKnowledgeSliderCh(val)}
              />
            </div>

            <span className="text-[11px] font-mono text-[#5C574F] shrink-0">
              0 → 第 {maxUnlockedCh} 章（生效事实 {factsAtCh.length} 条）
            </span>
          </div>

          {/* Modular Category Pills */}
          <div className="flex flex-wrap items-center gap-1.5">
            {KIND_TABS.map((t) => {
              const Icon = t.icon;
              const active = kindTab === t.id;
              return (
                <button
                  key={t.id}
                  onClick={() => setKnowledgeSelectedKind(t.id)}
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium transition-all cursor-pointer",
                    active
                      ? "bg-[#5654C7] text-white shadow-xs"
                      : "bg-[#F2EFE9] text-[#5C574F] hover:bg-[#E8E4DC] hover:text-[#26231E]"
                  )}
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span>{t.label}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Main Content Area */}
      <div className="flex-1 overflow-y-auto px-6 py-5">
        <div className="mx-auto max-w-5xl">
          {kindTab === "threads" ? (
            /* Foreshadowing Threads Modular Cards */
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {threadStatuses.map((th) => {
                const isResolved = th.resolved !== null;
                const isPlanted = th.planted !== null;
                const isOverdue = !isResolved && th.payoff_ch <= knowledgeSliderCh;

                return (
                  <div
                    key={th.id}
                    className="flex flex-col justify-between rounded-2xl border border-black/[0.07] bg-white p-4 shadow-[0_2px_8px_rgba(38,35,30,0.03)]"
                  >
                    <div className="space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <span className="font-mono text-[11px] text-[#8E887E]">
                          {th.id}
                        </span>
                        <Badge
                          variant={
                            isResolved
                              ? "sage"
                              : isOverdue
                              ? "rose"
                              : isPlanted
                              ? "default"
                              : "neutral"
                          }
                        >
                          {isResolved
                            ? `第 ${th.resolved} 章已回收`
                            : isOverdue
                            ? `超期未收（计划第 ${th.payoff_ch} 章）`
                            : isPlanted
                            ? `第 ${th.planted} 章已埋 · 推进 ${th.advanced.length} 次`
                            : `待埋设（计划第 ${th.plant_ch} 章）`}
                        </Badge>
                      </div>
                      <h3 className="font-serif text-sm font-semibold text-[#26231E] leading-relaxed">
                        {th.title}
                      </h3>
                    </div>

                    <div className="mt-3 border-t border-black/[0.05] pt-2.5 flex items-center justify-between text-[11px] text-[#7A746B]">
                      <span>
                        规划区间：第 {th.plant_ch} 章埋 → 第 {th.payoff_ch} 章收
                      </span>
                      {th.advanced.length > 0 && (
                        <span className="font-mono text-[#5654C7]">
                          呼应章：{th.advanced.join(", ")}
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : kindTab === "rules" ? (
            /* World Realms & Rules */
            <div className="space-y-4">
              <div className="rounded-2xl border border-black/[0.07] bg-white p-5 shadow-xs">
                <h3 className="text-xs font-semibold tracking-wider text-[#8E887E] uppercase mb-3">
                  修行境界阶梯（用于规则检测器校验越阶与境界倒退）
                </h3>
                <div className="flex flex-wrap items-center gap-2">
                  {worldRules
                    .filter((r) => r.kind === "realm")
                    .sort((a, b) => a.rank - b.rank)
                    .map((r, idx, arr) => (
                      <React.Fragment key={r.key}>
                        <div className="rounded-xl border border-[#5654C7]/20 bg-[#EEF0FC]/60 px-3.5 py-2 text-center">
                          <div className="text-[10px] font-mono text-[#6E685F]">
                            RANK {r.rank + 1}
                          </div>
                          <div className="font-serif text-sm font-semibold text-[#353399]">
                            {r.value}
                          </div>
                        </div>
                        {idx < arr.length - 1 && (
                          <span className="text-[#9E988E] font-mono">→</span>
                        )}
                      </React.Fragment>
                    ))}
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {worldRules
                  .filter((r) => r.kind !== "realm")
                  .map((r) => (
                    <div
                      key={`${r.kind}-${r.key}`}
                      className="rounded-2xl border border-black/[0.07] bg-white p-4 shadow-xs"
                    >
                      <div className="flex items-center justify-between mb-1.5">
                        <span className="font-semibold text-xs text-[#26231E]">
                          {r.key}
                        </span>
                        <Badge variant="neutral">{r.kind}</Badge>
                      </div>
                      <p className="text-xs leading-relaxed text-[#5C574F]">
                        {r.value}
                      </p>
                    </div>
                  ))}
              </div>
            </div>
          ) : (
            /* Modular Entity Cards + Right Temporal Evolution Inspector */
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-2 gap-3 content-start">
                {filteredEntities
                  .filter((e) => e.kind === kindTab)
                  .map((ent) => {
                    const entFacts = factsAtCh.filter((f) => f.entity === ent.id);
                    const isSelected = selectedEntity?.id === ent.id;
                    const isPinned = pinnedEntityIds.includes(ent.id);

                    return (
                      <div
                        key={ent.id}
                        onClick={() => setSelectedEntityId(ent.id)}
                        className={cn(
                          "group rounded-2xl border bg-white p-3.5 transition-all cursor-pointer",
                          isSelected
                            ? "border-[#5654C7] ring-2 ring-[#5654C7]/15 shadow-sm"
                            : "border-black/[0.07] hover:border-black/[0.15] shadow-[0_1px_4px_rgba(38,35,30,0.03)]"
                        )}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="flex items-center gap-1.5">
                              <h3 className="font-serif text-base font-semibold text-[#26231E]">
                                {ent.name}
                              </h3>
                              <Badge
                                variant={ent.status === "proposed" ? "amber" : "neutral"}
                                className="text-[10px] px-1.5 py-0"
                              >
                                {ent.status === "proposed"
                                  ? "提议新实体"
                                  : ent.tier === "main"
                                  ? "核心"
                                  : KIND_LABEL[ent.kind]}
                              </Badge>
                            </div>
                            <div className="mt-0.5 font-mono text-[10.5px] text-[#8E887E]">
                              {ent.id}
                              {ent.aliases.length > 0 && ` · 别名：${ent.aliases.slice(0, 3).join(" / ")}`}
                            </div>
                          </div>

                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              pinEntity(ent.id);
                            }}
                            className={cn(
                              "shrink-0 whitespace-nowrap rounded-lg px-2 py-0.5 text-[10.5px] transition-colors cursor-pointer",
                              isPinned
                                ? "bg-[#E6F2EA] text-[#225B3A]"
                                : "bg-[#F2EFE9] text-[#6E685F] hover:bg-[#EEF0FC] hover:text-[#4745B3]"
                            )}
                          >
                            {isPinned ? "已钉 @" : "+ 钉入 @"}
                          </button>
                        </div>

                        {/* Live Slot Snapshot at knowledgeSliderCh */}
                        <div className="mt-3 space-y-1 border-t border-black/[0.05] pt-2.5">
                          {entFacts.length === 0 ? (
                            <div className="text-[11px] text-[#9E988E]">
                              截至第 {knowledgeSliderCh} 章暂无显式槽位记录
                            </div>
                          ) : (
                            entFacts.slice(0, 4).map((f) => (
                              <div
                                key={f.id}
                                className="flex items-baseline justify-between gap-2 text-[11.5px]"
                              >
                                <span className="shrink-0 text-[#7A746B]">
                                  {f.key
                                    ? `${f.slot}[${entityLabel(entities, f.key)}]`
                                    : f.slot}
                                </span>
                                <span className="truncate font-medium text-[#26231E]">
                                  {f.slot === "位置"
                                    ? entityLabel(entities, f.value)
                                    : f.value}
                                </span>
                              </div>
                            ))
                          )}
                          {entFacts.length > 4 && (
                            <div className="text-[10.5px] text-[#5654C7]">
                              + 其余 {entFacts.length - 4} 条生效状态…
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}
              </div>

              {/* Right Column: Selected Entity Full Temporal Evolution Timeline */}
              <div className="lg:col-span-5">
                {selectedEntity && (
                  <div className="sticky top-0 rounded-2xl border border-black/[0.08] bg-white p-4 shadow-[0_4px_16px_rgba(38,35,30,0.04)]">
                    <div className="flex items-center justify-between border-b border-black/[0.06] pb-3">
                      <div>
                        <div className="flex items-center gap-2">
                          <h3 className="font-serif text-base font-semibold text-[#26231E]">
                            {selectedEntity.name} · 跨章节状态演化
                          </h3>
                          <span className="font-mono text-[11px] text-[#8E887E]">
                            {selectedEntity.id}
                          </span>
                        </div>
                        <p className="mt-0.5 text-[11px] text-[#7A746B]">
                          半开区间 [from_ch, to_ch) 完整变迁链与原句证据
                        </p>
                      </div>
                    </div>

                    <div className="mt-3 max-h-[520px] space-y-2.5 overflow-y-auto pr-1">
                      {selectedEntityTimeline.length === 0 ? (
                        <p className="py-6 text-center text-xs text-[#8E887E]">
                          该实体暂无时态变更轨迹
                        </p>
                      ) : (
                        selectedEntityTimeline.map((f) => {
                          const isActiveAtSlider = isFactActiveAt(f, knowledgeSliderCh, chapterSeq);

                          return (
                            <div
                              key={f.id}
                              className={cn(
                                "rounded-xl border p-3 transition-colors",
                                isActiveAtSlider
                                  ? "border-[#5654C7]/25 bg-[#EEF0FC]/40"
                                  : "border-black/[0.05] bg-[#FAF9F6] opacity-65"
                              )}
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-mono text-[10.5px] font-medium text-[#5654C7]">
                                  #{f.id} · 第 {f.from_ch} 章
                                  {f.to_ch !== null ? ` → 第 ${f.to_ch} 章结束` : " → 持续生效"}
                                </span>
                                {isActiveAtSlider && (
                                  <span className="inline-flex items-center gap-0.5 text-[10px] font-medium text-[#225B3A]">
                                    <CheckCircle2 className="h-3 w-3" />
                                    当前生效
                                  </span>
                                )}
                              </div>

                              <div className="mt-1 text-xs font-medium text-[#26231E]">
                                <span className="text-[#6E685F]">
                                  {f.key
                                    ? `${f.slot}[${entityLabel(entities, f.key)}]`
                                    : f.slot}
                                  ：
                                </span>
                                {f.slot === "位置"
                                  ? entityLabel(entities, f.value)
                                  : f.value}
                              </div>

                              {f.quote && (
                                <div className="mt-1.5 flex items-start justify-between gap-2 rounded-lg bg-white/80 px-2 py-1.5 text-[11px] text-[#6E685F] border border-black/[0.04]">
                                  <span className="inline-flex items-start gap-1 leading-snug">
                                    <Quote className="mt-0.5 h-3 w-3 shrink-0 text-[#9E988E]" />
                                    <span>「{f.quote}」</span>
                                  </span>
                                  {f.source_ch > 0 && (
                                    <button
                                      onClick={() => selectChapter(f.source_ch)}
                                      className="shrink-0 font-mono text-[10px] text-[#5654C7] hover:underline cursor-pointer"
                                    >
                                      跳第{f.source_ch}章
                                    </button>
                                  )}
                                </div>
                              )}
                            </div>
                          );
                        })
                      )}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
