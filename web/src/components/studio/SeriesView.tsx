"use client";

import React, { useMemo, useState } from "react";
import { BookPlus, GitBranch, Layers, UserPlus } from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { BookInfo, Entity, NewBookForm } from "@/types/studio";

/** 部的显示名：没起名的老项目第一部按写作顺序叫「第 N 部」 */
export function bookLabel(b: BookInfo): string {
  return b.title || `第 ${b.seq} 部`;
}

/** 前传 = 写得比某一部晚、时间线上却在它前面（D36）。纯展示用，seq / replay 都在后端算 */
export function isPrequel(b: BookInfo, books: BookInfo[]): boolean {
  return books.some((o) => o.seq < b.seq && o.timeline_order > b.timeline_order);
}

const MODE_LABEL: Record<string, string> = { sequential: "连续", episodic: "单元剧" };

/**
 * 连载管理（P7，D37–D42）：各部在时间线上的位置、分卷、引入的配角、部末没收的线索，以及新开一部。
 * 规则都在后端：能不能新开、线索怎么处理、配角可见性都由后端判定，这里只把操作和后端的拒绝原因摆出来。
 */
export function SeriesView() {
  const {
    liveSnapshot,
    dataSourceMode,
    liveRunner,
    liveBusy,
    startNewBook,
    resolveBookThread,
    addBookCast,
    setCenterView,
    setWorkspaceMode,
    selectChapter,
  } = useStudioStore();

  const books = useMemo(() => liveSnapshot?.books ?? [], [liveSnapshot]);
  const entities: Entity[] = useMemo(() => liveSnapshot?.entities ?? [], [liveSnapshot]);
  const nameOf = (id: string) => entities.find((e) => e.id === id)?.name || id;
  const finals = useMemo(() => new Set((liveSnapshot?.chapters ?? []).filter((c) => c.final).map((c) => c.ch)), [liveSnapshot]);

  if (dataSourceMode !== "live" || !liveSnapshot) {
    return (
      <div className="flex h-full items-center justify-center bg-[#FCFBF9] text-sm text-[#7A746B]">
        连载管理只在 Live 模式下可用（数据来自后端的部 / 卷表）。
      </div>
    );
  }

  const m = liveSnapshot.machine;
  const active = books.find((b) => b.active) ?? books[books.length - 1];
  const busy = liveRunner.running || !!liveBusy;
  const seriesThreads = (liveSnapshot.threads ?? []).filter((t) => t.scope === "series" && t.status !== "closed" && t.resolved == null);

  return (
    <div className="flex h-full flex-col overflow-y-auto bg-[#FCFBF9] px-8 py-6">
      <div className="mx-auto w-full max-w-4xl space-y-5 pb-16">
        <div className="border-b border-black/[0.06] pb-4">
          <div className="flex items-center gap-2">
            <Badge variant="default">
              <Layers className="h-3 w-3" />
              连载管理
            </Badge>
            <span className="text-xs text-[#7A746B]">
              共 {books.length} 部 · 按故事时间线排列 · 正在写《{active ? bookLabel(active) : "—"}》
            </span>
          </div>
          <h1 className="mt-1 font-serif text-2xl font-bold text-[#26231E]">部与卷</h1>
          <p className="mt-1 text-xs leading-relaxed text-[#7A746B]">
            单本、上下册、多部连载用同一套结构：一部 = 一轮粗纲规划，卷在粗纲里分好。别部的配角要显式引入才可见；
            写前传时看不到时间线更晚的部，但会检查不能写死后作里还活着的人。
          </p>
        </div>

        {books.map((b) => (
          <BookCard
            key={b.id}
            book={b}
            books={books}
            entities={entities}
            nameOf={nameOf}
            finals={finals}
            busy={busy}
            machineState={m.state}
            onClose={(tid) => resolveBookThread(tid, "close")}
            onPromote={(tid) => resolveBookThread(tid, "promote")}
            onAddCast={(ids) => addBookCast(b.id, ids)}
            onOpenOutline={() => {
              setWorkspaceMode("director");
              setCenterView("outline");
            }}
            onOpenChapter={(ch) => {
              setWorkspaceMode("writer");
              selectChapter(ch);
              setCenterView("chapter");
            }}
          />
        ))}

        {seriesThreads.length > 0 && (
          <div className="rounded-2xl border border-black/[0.07] bg-white p-4 space-y-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-[#26231E]">
              <GitBranch className="h-4 w-4 text-[#5654C7]" />
              跨部线索（还没收）
            </div>
            {seriesThreads.map((t) => {
              const pay = books.find((b) => b.id === t.planned_payoff_book);
              return (
                <div key={t.id} className="flex items-center justify-between gap-2 text-xs text-[#3B3730]">
                  <span>
                    <span className="font-mono text-[#8E887E]">{t.id}</span> {t.title}
                  </span>
                  <span className="text-[#7A746B]">
                    {t.planted ? `第 ${t.planted} 章埋` : "未埋"} · {pay ? `计划在《${bookLabel(pay)}》收` : "收束的部未定"}
                  </span>
                </div>
              );
            })}
          </div>
        )}

        <NewBookPanel books={books} active={active} machineState={m.state} busy={busy} onStart={startNewBook} />
      </div>
    </div>
  );
}

function BookCard({
  book: b,
  books,
  entities,
  nameOf,
  finals,
  busy,
  machineState,
  onClose,
  onPromote,
  onAddCast,
  onOpenOutline,
  onOpenChapter,
}: {
  book: BookInfo;
  books: BookInfo[];
  entities: Entity[];
  nameOf: (id: string) => string;
  finals: Set<number>;
  busy: boolean;
  machineState: string;
  onClose: (tid: string) => void;
  onPromote: (tid: string) => void;
  onAddCast: (ids: string[]) => void;
  onOpenOutline: () => void;
  onOpenChapter: (ch: number) => void;
}) {
  const [pick, setPick] = useState("");
  const total = Math.max(0, b.last_ch - b.first_ch + 1);
  let done = 0;
  for (let ch = b.first_ch; ch <= b.last_ch; ch++) if (finals.has(ch)) done++;
  const finished = total > 0 && done === total;
  // 部末线索：整部写完之后才要求处理（D41），写到一半时它们只是还没到回收的章
  const showThreadActions = finished && b.open_threads.length > 0;
  // 可引入的别部配角：只属于别的部（scope=book）、本部还没引入的
  const candidates = entities.filter(
    (e) => e.scope === "book" && e.owner_id && e.owner_id !== b.id && !b.cast.includes(e.id)
  );
  const pendingOutline = b.outline && !b.outline.approved;

  return (
    <div
      className={cn(
        "rounded-2xl border bg-white p-4 space-y-3 shadow-[0_1px_3px_rgba(38,35,30,0.03)]",
        b.active ? "border-[#5654C7]/30" : "border-black/[0.07]"
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-mono text-[11px] text-[#8E887E]">时间线第 {b.timeline_order} · 写作第 {b.seq}</span>
            <Badge variant="neutral">{MODE_LABEL[b.continuity_mode] || b.continuity_mode}</Badge>
            {isPrequel(b, books) && <Badge variant="amber">前传</Badge>}
            {b.active ? (
              <Badge variant="default">正在写 · {machineState}</Badge>
            ) : finished ? (
              <Badge variant="sage">已写完</Badge>
            ) : null}
          </div>
          <h2 className="mt-1 font-serif text-lg font-semibold text-[#26231E]">《{bookLabel(b)}》</h2>
          {b.brief && <p className="mt-0.5 text-xs text-[#7A746B]">{b.brief}</p>}
        </div>
        <button
          onClick={() => onOpenChapter(b.first_ch)}
          className="text-right text-xs text-[#5C574F] hover:text-[#4745B3] cursor-pointer"
        >
          第 {b.first_ch}–{b.last_ch} 章
          <br />
          <span className="font-mono text-[11px] text-[#8E887E]">
            已定稿 {done}/{total}
          </span>
        </button>
      </div>

      {b.volumes.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {b.volumes.map((v, i) => (
            <span
              key={v.id}
              className="rounded-lg border border-black/[0.05] bg-[#FAF9F6] px-2 py-1 text-[11px] text-[#5C574F]"
            >
              第 {i + 1} 卷{v.title ? `《${v.title}》` : ""}
              {v.first_ch != null ? ` · 第 ${v.first_ch}–${v.last_ch} 章` : ""}
            </span>
          ))}
        </div>
      )}

      {pendingOutline && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#9A5B13]/20 bg-[#FEF5E7]/60 px-3 py-2 text-xs text-[#7A4A12]">
          <span>
            本部粗纲待批（AWAIT_OUTLINE）：引入配角{" "}
            {b.outline!.cast_import.length ? b.outline!.cast_import.map(nameOf).join("、") : "（无）"}；新线索{" "}
            {b.outline!.threads.length ? b.outline!.threads.map((t) => t.title).join("、") : "（无）"}
          </span>
          <Button size="sm" variant="secondary" onClick={onOpenOutline}>
            去粗纲页审批
          </Button>
        </div>
      )}

      {(b.cast.length > 0 || (b.active && candidates.length > 0)) && (
        <div className="space-y-1.5">
          <div className="text-[11px] font-medium text-[#8E887E]">引入的别部配角</div>
          <div className="flex flex-wrap items-center gap-1.5">
            {b.cast.length ? (
              b.cast.map((id) => (
                <Badge key={id} variant="neutral">
                  {nameOf(id)}
                </Badge>
              ))
            ) : (
              <span className="text-xs text-[#8E887E]">（无）</span>
            )}
            {b.active && candidates.length > 0 && (
              <span className="inline-flex items-center gap-1">
                <select
                  value={pick}
                  onChange={(e) => setPick(e.target.value)}
                  className="rounded-md border border-black/10 bg-white px-1.5 py-0.5 text-[11px] text-[#5C574F]"
                  title="写到一半要加回别部的配角（D37）"
                >
                  <option value="">选择要引入的配角…</option>
                  {candidates.map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.name}（{bookLabel(books.find((o) => o.id === e.owner_id) ?? ({ seq: 0, title: e.owner_id } as BookInfo))}）
                    </option>
                  ))}
                </select>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={!pick || busy}
                  onClick={() => {
                    onAddCast([pick]);
                    setPick("");
                  }}
                >
                  <UserPlus className="h-3.5 w-3.5" />
                  引入
                </Button>
              </span>
            )}
          </div>
        </div>
      )}

      {showThreadActions && (
        <div className="space-y-1.5 rounded-xl border border-[#98323B]/15 bg-[#FBEFF0]/50 p-3">
          <div className="text-xs font-medium text-[#98323B]">
            本部写完了，还有 {b.open_threads.length} 条本部线索没收：每条要么收掉，要么升级成跨部线索，之后才能新开一部
          </div>
          {b.open_threads.map((t) => (
            <div key={t.id} className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#3B3730]">
              <span>
                <span className="font-mono text-[#8E887E]">{t.id}</span> {t.title}
                <span className="text-[#8E887E]">
                  {" "}
                  · 计划第 {t.plant_ch} 章埋、第 {t.payoff_ch} 章收{t.planted ? `（已在第 ${t.planted} 章埋）` : "（还没埋）"}
                </span>
              </span>
              <span className="inline-flex gap-1">
                <Button size="sm" variant="secondary" disabled={busy} onClick={() => onClose(t.id)}>
                  收掉
                </Button>
                <Button size="sm" variant="secondary" disabled={busy} onClick={() => onPromote(t.id)}>
                  升级为跨部
                </Button>
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function NewBookPanel({
  books,
  active,
  machineState,
  busy,
  onStart,
}: {
  books: BookInfo[];
  active: BookInfo | undefined;
  machineState: string;
  busy: boolean;
  onStart: (f: NewBookForm) => void;
}) {
  const last = books[books.length - 1];
  const [title, setTitle] = useState("");
  const [nText, setNText] = useState("10");
  const [place, setPlace] = useState("");
  const [mode, setMode] = useState<"sequential" | "episodic">("sequential");
  const [brief, setBrief] = useState("");
  const n = Math.min(200, Math.max(1, parseInt(nText, 10) || 10));
  const where = place || (last ? `after:${last.id}` : "");

  // 后端 start_book 的两个前提，提前在界面上说清楚；真正的判定仍以后端为准
  const blocked =
    machineState !== "DONE"
      ? `当前这部还没写完（状态 ${machineState}），写完后才能新开一部`
      : active && active.open_threads.length
      ? `《${bookLabel(active)}》还有 ${active.open_threads.length} 条本部线索没收，先在上面处理`
      : busy
      ? "后端正在处理，稍等"
      : "";

  return (
    <div className="rounded-2xl border border-dashed border-[#5654C7]/30 bg-[#EEF0FC]/25 p-4 space-y-3">
      <div className="flex items-center gap-2 text-sm font-semibold text-[#26231E]">
        <BookPlus className="h-4 w-4 text-[#5654C7]" />
        新开一部
      </div>

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <label className="space-y-1 text-xs text-[#3B3730]">
          <span className="font-medium">书名</span>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="例如：灯塔多亮一刻钟 · 下"
            className="w-full rounded-xl border border-black/[0.1] bg-white px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
          />
        </label>
        <label className="space-y-1 text-xs text-[#3B3730]">
          <span className="font-medium">本部章数</span>
          <input
            type="number"
            min={1}
            max={200}
            value={nText}
            onChange={(e) => setNText(e.target.value)}
            onBlur={() => setNText(String(n))}
            className="w-full rounded-xl border border-black/[0.1] bg-white px-3 py-2 font-mono text-xs focus:border-[#5654C7] focus:outline-none"
          />
        </label>
        <label className="space-y-1 text-xs text-[#3B3730]">
          <span className="font-medium">放在故事时间线的哪里</span>
          <select
            value={where}
            onChange={(e) => setPlace(e.target.value)}
            className="w-full rounded-xl border border-black/[0.1] bg-white px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
          >
            {books.map((b) => (
              <option key={`after:${b.id}`} value={`after:${b.id}`}>
                接在《{bookLabel(b)}》之后（续作）
              </option>
            ))}
            {books.map((b) => (
              <option key={`before:${b.id}`} value={`before:${b.id}`}>
                放在《{bookLabel(b)}》之前（前传）
              </option>
            ))}
          </select>
        </label>
        <div className="space-y-1 text-xs text-[#3B3730]">
          <span className="font-medium">连续性</span>
          <div className="flex gap-3 pt-1.5">
            {(["sequential", "episodic"] as const).map((k) => (
              <label key={k} className="inline-flex items-center gap-1 cursor-pointer">
                <input type="radio" checked={mode === k} onChange={() => setMode(k)} />
                {MODE_LABEL[k]}
              </label>
            ))}
          </div>
          <p className="text-[11px] leading-relaxed text-[#8E887E]">
            {mode === "sequential"
              ? "前作的配角、线索、备注按需继承（配角仍要显式引入）。"
              : "各部自己的配角、线索、备注互相隔离；主角等核心人物的状态照常延续。"}
          </p>
        </div>
      </div>

      <label className="block space-y-1 text-xs text-[#3B3730]">
        <span className="font-medium">本部一句话梗概（交给 Architect 规划粗纲）</span>
        <textarea
          value={brief}
          onChange={(e) => setBrief(e.target.value)}
          rows={2}
          className="w-full rounded-xl border border-black/[0.1] bg-white px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
        />
      </label>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-[11px] text-[#98323B]">{blocked}</span>
        <Button
          disabled={!!blocked || !title.trim()}
          onClick={() => {
            const [rel, bid] = where.split(":");
            onStart({
              title: title.trim(),
              n_chapters: n,
              continuity_mode: mode,
              brief: brief.trim(),
              ...(rel === "before" ? { before: bid } : rel === "after" ? { after: bid } : {}),
            });
          }}
        >
          <BookPlus className="h-4 w-4" />
          新开一部并规划粗纲
        </Button>
      </div>
    </div>
  );
}
