"use client";

import React from "react";
import { Bot, ShieldCheck, UserCheck } from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";
import { approvalNoteLabel, GATE_LABEL } from "@/lib/liveMapper";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { ApprovalRow } from "@/types/studio";

function fmtTs(ts: number): string {
  const d = new Date(ts * 1000);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

function ApprovalChip({ a, prefix = "" }: { a: ApprovalRow; prefix?: string }) {
  const auto = a.by === "auto";
  const note = approvalNoteLabel(a.note);
  return (
    <span
      title={`${fmtTs(a.ts)} · 模式 ${a.preset}${a.version ? ` · v${a.version}` : ""}${a.note ? ` · ${a.note}` : ""}`}
      className={cn(
        "inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5",
        a.gate === "review"
          ? "border-[#225B3A]/20 bg-[#E6F2EA] text-[#225B3A]"
          : auto
          ? "border-[#9A5B13]/20 bg-[#FEF5E7] text-[#9A5B13]"
          : "border-black/[0.07] bg-[#FAF9F6] text-[#5C574F]"
      )}
    >
      {a.gate === "review" ? (
        <ShieldCheck className="h-3 w-3" />
      ) : auto ? (
        <Bot className="h-3 w-3" />
      ) : (
        <UserCheck className="h-3 w-3" />
      )}
      {prefix}
      {GATE_LABEL[a.gate] || a.gate} · {auto ? "自动" : "人工"}
      {note && <span className="opacity-75">（{note}）</span>}
    </span>
  );
}

/**
 * 设定集 / 粗纲 / 接管这些整部级审批点的留痕（snapshot 的 book_approvals）。
 * 多部时标出是哪一部的（每部的粗纲各批一次）。
 */
export function BookApprovalTrail({ gates, className }: { gates: string[]; className?: string }) {
  const live = useStudioStore((s) => s.dataSourceMode === "live");
  const all = useStudioStore((s) => s.liveSnapshot?.book_approvals);
  const books = useStudioStore((s) => s.liveSnapshot?.books);
  const rows = (all || []).filter((a) => gates.includes(a.gate));
  if (!live || !rows.length) return null;
  const multi = (books?.length || 0) > 1;
  const bookName = (bid?: string | null) => {
    const b = books?.find((x) => x.id === bid);
    return b ? `《${b.title || `第 ${b.seq} 部`}》` : "";
  };
  return (
    <div className={cn("flex flex-wrap items-center gap-1.5 text-[11px]", className)}>
      <span className="mr-0.5 text-[#8E887E]">审批留痕</span>
      {rows.map((a, i) => (
        <ApprovalChip key={i} a={a} prefix={multi ? bookName(a.book_id) : ""} />
      ))}
    </div>
  );
}

/**
 * 本章的审批留痕（D34）：每次离开审批点谁放行的（人工 / 自动值守）、当时的写作模式、备注。
 * 自动放行过、还没人补审的已定稿章，给出补审入口：补审只是「作者看过了」，
 * 要改正文就直接编辑保存，要改设定走 Router（D20、D21），不另造修改通道。
 */
export function ApprovalTrail({ ch }: { ch: number }) {
  const { chapters, dataSourceMode, postReviewChapter, liveBusy } = useStudioStore();
  const meta = chapters.find((c) => c.ch === ch);
  const rows: ApprovalRow[] = meta?.approvals || [];
  if (dataSourceMode !== "live" || !rows.length) return null;
  const pending = meta?.final ? meta.auto_gates || [] : [];

  return (
    <div className="mb-6 space-y-2">
      <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
        <span className="mr-0.5 text-[#8E887E]">审批留痕</span>
        {rows.map((a, i) => (
          <ApprovalChip key={i} a={a} />
        ))}
      </div>

      {pending.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#9A5B13]/20 bg-[#FEF5E7]/60 px-3 py-2 text-[11.5px] text-[#7A4A12]">
          <span>
            本章的{pending.map((g) => GATE_LABEL[g] || g).join("、")}由自动值守放行，还没人看过。看完可标记已补审；
            要改正文直接编辑保存，要改设定用副驾（Router）。
          </span>
          <Button size="sm" variant="secondary" disabled={!!liveBusy} onClick={() => postReviewChapter(ch)}>
            <ShieldCheck className="h-3.5 w-3.5" />
            标记已补审
          </Button>
        </div>
      )}
    </div>
  );
}
