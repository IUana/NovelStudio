"use client";

import React, { useMemo, useState } from "react";
import { Download, FileText, X, CheckCircle2 } from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";
import { studioApi } from "@/lib/apiClient";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function ExportBookModal() {
  const {
    exportModalOpen,
    setExportModalOpen,
    bookTitle,
    chapters,
    versionsMap,
    activeCh,
    workingParagraphs,
    canonCommittedChs,
    dataSourceMode,
    showToast,
  } = useStudioStore();

  const [fmt, setFmt] = useState<"md" | "txt">("md");
  const [includeDraft, setIncludeDraft] = useState(true);

  const compiled = useMemo(() => {
    if (!exportModalOpen) return { text: "", chCount: 0, charCount: 0 };
    const blocks: string[] = [fmt === "md" ? `# 《${bookTitle}》` : `《${bookTitle}》`];
    let chCount = 0;
    let charCount = 0;

    for (const ch of chapters) {
      const isFinal = canonCommittedChs.includes(ch.ch) || ch.final;
      if (!isFinal && !includeDraft) continue;

      let paras: string[] = [];
      if (ch.ch === activeCh && workingParagraphs.length > 0) {
        paras = workingParagraphs.map((p) => p.text.trim()).filter(Boolean);
      } else if (ch.current && versionsMap[String(ch.current)]) {
        paras = versionsMap[String(ch.current)].paragraphs
          .map((p) => p.text.trim())
          .filter(Boolean);
      }
      if (paras.length === 0) continue;

      chCount++;
      charCount += paras.reduce((a, b) => a + b.length, 0);
      const head = `第${ch.ch}章 ${ch.title}`.trim() + (isFinal ? "" : "（草稿）");
      const body =
        fmt === "md"
          ? paras.join("\n\n")
          : paras.map((p) => `\u3000\u3000${p}`).join("\n\n");
      blocks.push(fmt === "md" ? `## ${head}\n\n${body}` : `${head}\n\n${body}`);
    }

    return {
      text: blocks.join(fmt === "md" ? "\n\n" : "\n\n\n") + "\n",
      chCount,
      charCount,
    };
  }, [
    exportModalOpen,
    fmt,
    includeDraft,
    bookTitle,
    chapters,
    versionsMap,
    activeCh,
    workingParagraphs,
    canonCommittedChs,
  ]);

  if (!exportModalOpen) return null;

  const handleDownload = async () => {
    let downloadText = compiled.text;
    let filename = `${bookTitle}.${fmt}`;

    if (dataSourceMode === "live") {
      try {
        const res = await studioApi.exportBook(fmt, false, includeDraft);
        if (res.content) downloadText = res.content;
        if (res.filename) filename = res.filename;
      } catch {
        // Fallback to local compiled content
      }
    }

    const blob = new Blob([downloadText], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
    showToast(`已导出《${bookTitle}》（共 ${compiled.chCount} 章 · ${compiled.charCount.toLocaleString()} 字）`);
    setExportModalOpen(false);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 p-4 backdrop-blur-xs select-none"
      onClick={() => setExportModalOpen(false)}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md overflow-hidden rounded-3xl border border-black/[0.08] bg-[#FCFBF9] shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-black/[0.06] bg-white px-5 py-4">
          <div className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-[#5654C7]" />
            <h3 className="font-serif text-base font-bold text-[#26231E]">
              导出《{bookTitle}》成书
            </h3>
          </div>
          <button
            onClick={() => setExportModalOpen(false)}
            className="rounded-lg p-1 text-[#8E887E] hover:bg-[#F2EFE9] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4 p-5">
          <div className="space-y-1.5">
            <div className="text-xs font-medium text-[#3B3730]">选择导出格式</div>
            <div className="grid grid-cols-2 gap-2">
              <button
                onClick={() => setFmt("md")}
                className={cn(
                  "rounded-xl border p-3 text-left text-xs cursor-pointer",
                  fmt === "md"
                    ? "border-[#5654C7] bg-[#EEF0FC]/60 font-semibold text-[#353399]"
                    : "border-black/[0.08] bg-white text-[#5C574F]"
                )}
              >
                <div>Markdown (.md)</div>
                <div className="mt-0.5 text-[10.5px] font-normal opacity-80">保留书名与二级章标题层级</div>
              </button>
              <button
                onClick={() => setFmt("txt")}
                className={cn(
                  "rounded-xl border p-3 text-left text-xs cursor-pointer",
                  fmt === "txt"
                    ? "border-[#5654C7] bg-[#EEF0FC]/60 font-semibold text-[#353399]"
                    : "border-black/[0.08] bg-white text-[#5C574F]"
                )}
              >
                <div>纯文本 (.txt)</div>
                <div className="mt-0.5 text-[10.5px] font-normal opacity-80">自动段首空两格，适合网文平台上传</div>
              </button>
            </div>
          </div>

          <label className="flex items-center gap-2 text-xs text-[#4A453E] cursor-pointer">
            <input
              type="checkbox"
              checked={includeDraft}
              onChange={(e) => setIncludeDraft(e.target.checked)}
            />
            <span>同时包含当前正在撰写、尚未定稿的最新草稿章节</span>
          </label>

          <div className="flex items-center gap-2 rounded-xl bg-[#E6F2EA]/60 px-3.5 py-2.5 text-xs text-[#225B3A]">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>
              当前可导出 <strong>{compiled.chCount}</strong> 章，合计{" "}
              <strong>{compiled.charCount.toLocaleString()}</strong> 字
            </span>
          </div>
        </div>

        <div className="flex justify-end gap-2 border-t border-black/[0.06] bg-white px-5 py-3">
          <Button variant="outline" onClick={() => setExportModalOpen(false)}>
            取消
          </Button>
          <Button disabled={compiled.chCount === 0} onClick={handleDownload}>
            <Download className="h-3.5 w-3.5" />
            立即下载 .{fmt}
          </Button>
        </div>
      </div>
    </div>
  );
}
