"use client";

import React, { useMemo, useRef, useState } from "react";
import Image from "next/image";
import {
  Sparkles,
  FileUp,
  ScrollText,
  Compass,
  FolderOpen,
  ClipboardPaste,
  CheckCircle2,
  X,
  Loader2,
  FileText,
} from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";
import {
  analyzeStyleMetrics,
  parseManuscriptText,
  parseMultipleChapterFiles,
} from "@/lib/manuscriptParser";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { LauncherMode } from "@/types/studio";
import { cn } from "@/lib/utils";

const SAMPLE_UNFINISHED_MANUSCRIPT = `《烬雪孤刀行》

第1章 破庙残刀
腊月廿七，关外大雪封了马道。我蹲在破山神庙的漏风角落里，用一块鹿皮慢慢擦着膝上那柄断了刀尖的宿铁刀。
庙门外忽然响起一阵踩雪声，一步深、一步浅，来人左腿带着伤，怀里却死死护着一只密封的玄铁匣。

第2章 铁匣里的北镇抚司腰牌
那人在门槛处栽倒时，我看清了他衣领下露出的飞鱼暗纹。他把玄铁匣塞进我手里，只来得及吐出四个字：“别回京城。”
我撬开匣底暗扣，里头没有金银，只有半块染血的北镇抚司百户腰牌，和一张标着玉门关三处暗桩的羊皮图。`;

const SAMPLE_OUTLINE_DOC = `第3章 驿站试探：风雪被困榆林驿，掌柜暗中下蒙汗药夺匣，主角识破并反套出追兵乃锦衣卫千户陆沉。
第4章 玉门第一桩：抵达玉门关外老铁匠铺对暗号，却发现暗桩三日前已被灭口，炉灰里留着半枚西域火印。
第5章 夜渡黑水河：与自称寻找兄长的女医苏青结伴渡河，冰面遇伏，揭开铁匣腰牌牵涉边军粮饷亏空大案。`;

const IMPORT_STEPS = [
  "解析拆章并锁定原稿稳定段落 pid",
  "反推世界圣经与开篇初始状态槽位",
  "冷热分层抽取前文时态增量与伏笔",
  "统计 POV 硬指标并蒸馏角色口吻卡",
  "紧接断点状态规划后续续写粗纲",
];

export function ProjectLauncherModal() {
  const {
    launcherOpen,
    launcherInitialMode,
    closeLauncher,
    createNewNovelFromIdea,
    importContinuationNovel,
    dataSourceMode,
    styleAssets,
    setWorkspaceMode,
    setCenterView,
  } = useStudioStore();

  const [mode, setMode] = useState<LauncherMode>(launcherInitialMode);
  const [inputChannel, setInputChannel] = useState<"upload" | "paste" | "path">("upload");
  const [attachOutlineToo, setAttachOutlineToo] = useState(false);

  // Form states
  const [title, setTitle] = useState("");
  const [idea, setIdea] = useState("");
  // 输入框里保留作者正在敲的原文，用到时再夹到 1–200：以前每敲一个键就夹一次，想输 12 时敲下「1」就被改成 3，清空又跳回 24
  const [nChaptersText, setNChaptersText] = useState("24");
  const nChapters = Math.min(200, Math.max(1, parseInt(nChaptersText, 10) || 24));
  const [uploadedFiles, setUploadedFiles] = useState<Array<{ name: string; content: string }>>([]);
  const [manuscriptText, setManuscriptText] = useState("");
  const [manuscriptPath, setManuscriptPath] = useState("");
  const [outlineText, setOutlineText] = useState("");
  const [outlinePath, setOutlinePath] = useState("");
  const [prompt, setPrompt] = useState("");
  const [selectedStyleAssetId, setSelectedStyleAssetId] = useState<string>("");
  const [blendStyleOnContinue, setBlendStyleOnContinue] = useState<boolean>(true);

  // Import progress animation
  const [runningStep, setRunningStep] = useState<number | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const outlineFileRef = useRef<HTMLInputElement | null>(null);

  // Sync initial tab when opened
  React.useEffect(() => {
    if (launcherOpen) {
      setMode(launcherInitialMode);
      setRunningStep(null);
    }
  }, [launcherOpen, launcherInitialMode]);

  // Real-time preview of parsed chapters & statistical style!
  const livePreview = useMemo(() => {
    if (mode === "new") return null;
    if (inputChannel === "upload" && uploadedFiles.length > 0) {
      const parsed = parseMultipleChapterFiles(uploadedFiles);
      const metrics = analyzeStyleMetrics(parsed.chapters);
      return { ...parsed, metrics };
    }
    if (inputChannel === "paste" && manuscriptText.trim()) {
      const parsed = parseManuscriptText(manuscriptText, title || "粘贴残稿");
      const metrics = analyzeStyleMetrics(parsed.chapters);
      return { ...parsed, metrics };
    }
    return null;
  }, [mode, inputChannel, uploadedFiles, manuscriptText, title]);

  if (!launcherOpen) return null;

  const handleFileSelect = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const fl = e.target.files;
    if (!fl || fl.length === 0) return;
    const readAll: Array<{ name: string; content: string }> = [];
    for (const file of Array.from(fl)) {
      const content = await file.text();
      readAll.push({ name: file.name, content });
    }
    setUploadedFiles(readAll);
    if (!title && readAll.length === 1) {
      const cleaned = readAll[0].name.replace(/\.(txt|md)$/i, "");
      setTitle(cleaned);
    }
  };

  const handleOutlineFileSelect = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (!f) return;
    const txt = await f.text();
    setOutlineText(txt);
  };

  const handleSubmit = async () => {
    if (mode === "new") {
      if (!idea.trim()) return;
      setRunningStep(0);
      await new Promise((r) => setTimeout(r, 380));
      await createNewNovelFromIdea({
        title: title || "未命名新书",
        idea,
        nChapters,
        styleAssetId: selectedStyleAssetId || null,
      });
      setRunningStep(null);
      return;
    }

    // Run 5-step visual pipeline feedback for continuation / outline import
    for (let i = 0; i < IMPORT_STEPS.length; i++) {
      setRunningStep(i);
      await new Promise((r) => setTimeout(r, 260));
    }

    const hasManuscript =
      (inputChannel === "upload" && uploadedFiles.length > 0) ||
      (inputChannel === "paste" && manuscriptText.trim().length > 0) ||
      (inputChannel === "path" && manuscriptPath.trim().length > 0);
    const hasOutline =
      outlineText.trim().length > 0 || outlinePath.trim().length > 0;

    const effectiveMode =
      mode === "outline"
        ? hasManuscript
          ? "manuscript+outline"
          : "outline"
        : hasOutline && attachOutlineToo
        ? "manuscript+outline"
        : "manuscript";

    await importContinuationNovel({
      mode: effectiveMode,
      title: title || livePreview?.bookTitle || "续写新书",
      files: inputChannel === "upload" ? uploadedFiles : [],
      manuscriptText: inputChannel === "paste" ? manuscriptText : "",
      manuscriptPath: inputChannel === "path" ? manuscriptPath : "",
      outlineText,
      outlinePath,
      prompt,
      totalChapters: nChapters,
      styleAssetId: selectedStyleAssetId || null,
      blendStyle: blendStyleOnContinue,
    });
    setRunningStep(null);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 p-4 backdrop-blur-xs select-none"
      onClick={closeLauncher}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-3xl border border-black/[0.08] bg-[#FCFBF9] shadow-[0_24px_64px_rgba(38,35,30,0.22)]"
      >
        {/* Top Modal Header */}
        <div className="flex items-center justify-between border-b border-black/[0.06] bg-white px-6 py-4">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-black/[0.08] bg-[#F6F5F0] p-1.5">
              <Image
                src="/logo-mark.png"
                alt="NovelStudio"
                width={24}
                height={24}
                className="h-6 w-6 object-contain"
              />
            </span>
            <div>
              <h2 className="font-serif text-base font-bold text-[#26231E]">
                新建小说 / 导入残稿与提纲续写
              </h2>
              <p className="text-xs text-[#7A746B]">
                每部小说拥有独立 SQLite 时态记忆库，支持从零开书、未完残稿续写或按提纲重构思
              </p>
            </div>
          </div>
          <button
            onClick={closeLauncher}
            className="rounded-xl p-1.5 text-[#8E887E] hover:bg-[#F2EFE9] hover:text-[#26231E] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Mode Selector Cards */}
        <div className="grid grid-cols-3 gap-2.5 bg-[#F7F6F3] px-6 py-3.5 border-b border-black/[0.05]">
          <button
            onClick={() => setMode("continue")}
            className={cn(
              "flex flex-col items-start gap-1 rounded-2xl border p-3 text-left transition-all cursor-pointer",
              mode === "continue"
                ? "border-[#5654C7] bg-white shadow-xs ring-2 ring-[#5654C7]/15"
                : "border-black/[0.06] bg-white/70 hover:bg-white"
            )}
          >
            <div className="flex w-full items-center justify-between">
              <ScrollText className="h-4 w-4 text-[#5654C7]" />
              <Badge variant="sage" className="text-[10px] py-0">推荐续写</Badge>
            </div>
            <div className="text-xs font-semibold text-[#26231E]">导入未完残稿续写</div>
            <div className="text-[11px] text-[#7A746B] leading-snug">
              自动拆章落库、反推设定与文风口吻卡，紧接末章续写（可附原提纲）
            </div>
          </button>

          <button
            onClick={() => setMode("outline")}
            className={cn(
              "flex flex-col items-start gap-1 rounded-2xl border p-3 text-left transition-all cursor-pointer",
              mode === "outline"
                ? "border-[#5654C7] bg-white shadow-xs ring-2 ring-[#5654C7]/15"
                : "border-black/[0.06] bg-white/70 hover:bg-white"
            )}
          >
            <Compass className="h-4 w-4 text-[#5654C7]" />
            <div className="text-xs font-semibold text-[#26231E]">导入提纲重构思开书</div>
            <div className="text-[11px] text-[#7A746B] leading-snug">
              上传已有大纲或设定手稿，梳理为结构化圣经与逐章粗纲从第 1 章开写
            </div>
          </button>

          <button
            onClick={() => setMode("new")}
            className={cn(
              "flex flex-col items-start gap-1 rounded-2xl border p-3 text-left transition-all cursor-pointer",
              mode === "new"
                ? "border-[#5654C7] bg-white shadow-xs ring-2 ring-[#5654C7]/15"
                : "border-black/[0.06] bg-white/70 hover:bg-white"
            )}
          >
            <Sparkles className="h-4 w-4 text-[#5654C7]" />
            <div className="text-xs font-semibold text-[#26231E]">一句话灵感开新书</div>
            <div className="text-[11px] text-[#7A746B] leading-snug">
              输入核心创意前提，由 Story Architect 从零策划圣经、伏笔与全书粗纲
            </div>
          </button>
        </div>

        {/* Form Body */}
        <div className="flex-1 space-y-4 overflow-y-auto px-6 py-5 select-text">
          {/* Row 1: Title & Target Total Chapters */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="sm:col-span-2 space-y-1">
              <label className="text-xs font-medium text-[#3B3730]">
                小说书名（留空可从原稿《书名》或文件名自动提取）
              </label>
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="例如：烬雪孤刀行"
                className="w-full rounded-xl border border-black/[0.1] bg-white px-3 py-2 text-xs text-[#26231E] focus:border-[#5654C7] focus:outline-none"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium text-[#3B3730]">
                全书目标总章数
              </label>
              <input
                type="number"
                min={1}
                max={200}
                value={nChaptersText}
                onChange={(e) => setNChaptersText(e.target.value)}
                onBlur={() => setNChaptersText(String(nChapters))}
                className="w-full rounded-xl border border-black/[0.1] bg-white px-3 py-2 font-mono text-xs text-[#26231E] focus:border-[#5654C7] focus:outline-none"
              />
            </div>
          </div>

          {/* Global Style Asset Selector (Unified across New / Outline / Continuation) */}
          <div className="rounded-2xl border border-[#5654C7]/20 bg-[#EEF0FC]/35 p-3.5 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="text-xs font-semibold text-[#26231E]">
                {mode === "continue"
                  ? "续写文风策略（默认 100% 忠于原稿自蒸馏，也可叠加全局名家/RAG 文风卡）"
                  : "选择模仿 / 挂载全局文风卡（可选，同时驱动 Architect 章法与 Writer 行文）"}
              </label>
              <button
                type="button"
                onClick={() => {
                  closeLauncher();
                  setWorkspaceMode("director");
                  setCenterView("style");
                }}
                className="text-[11px] font-medium text-[#4745B3] hover:underline cursor-pointer"
              >
                去文风工坊蒸馏新作家/本地书 →
              </button>
            </div>
            <select
              value={selectedStyleAssetId}
              onChange={(e) => setSelectedStyleAssetId(e.target.value)}
              className="w-full rounded-xl border border-black/[0.1] bg-white px-3 py-2 text-xs text-[#26231E] focus:border-[#5654C7] focus:outline-none"
            >
              <option value="">
                {mode === "continue"
                  ? "默认：严格沿用已导入原稿自蒸馏文风与角色口吻"
                  : "不指定外部模仿对象（使用通用标准文学叙事）"}
              </option>
              {styleAssets.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                  {a.rag_enabled ? `（动态向量 RAG · ${a.chunk_count} 段）` : `（${a.tags.slice(0, 2).join("/")}）`}
                </option>
              ))}
            </select>
            {mode === "continue" && selectedStyleAssetId && (
              <label className="inline-flex items-center gap-2 pt-0.5 text-[11.5px] text-[#353399] cursor-pointer">
                <input
                  type="checkbox"
                  checked={blendStyleOnContinue}
                  onChange={(e) => setBlendStyleOnContinue(e.target.checked)}
                  className="rounded border-black/20"
                />
                <span>
                  启用「保设定换文笔」融合（推荐：锁定原稿人称/引号与既有角色口吻底色，仅叠加所选文风卡的修辞质感与章法节奏）
                </span>
              </label>
            )}
          </div>

          {mode === "new" ? (
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-[#3B3730]">
                一句话核心创意 / 故事钩子（Idea）
              </label>
              <textarea
                rows={5}
                value={idea}
                onChange={(e) => setIdea(e.target.value)}
                placeholder="例如：一个被逐出宗门的少年，在山门外的泥水里捡到一枚与当年灭门白鸦影一模一样的铜牌，决定从北境黑市一路查回山门……"
                className="w-full rounded-2xl border border-black/[0.1] bg-white p-3.5 text-xs leading-relaxed text-[#26231E] focus:border-[#5654C7] focus:outline-none"
              />
            </div>
          ) : (
            <>
              {/* Manuscript Input (shown when mode === 'continue') */}
              {mode === "continue" && (
                <div className="space-y-2 rounded-2xl border border-black/[0.07] bg-white p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-[#26231E]">
                      一、导入已写小说原稿（支持整本单文件或分章多文件）
                    </span>

                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => {
                          setInputChannel("paste");
                          setManuscriptText(SAMPLE_UNFINISHED_MANUSCRIPT);
                          setAttachOutlineToo(true);
                          setOutlineText(SAMPLE_OUTLINE_DOC);
                          setTitle("烬雪孤刀行");
                          setNChaptersText("12");
                          setPrompt("保持第一人称冷峻边塞武侠口吻，第 5 章引出女医苏青");
                        }}
                        className="rounded-lg bg-[#EEF0FC] px-2.5 py-1 text-[11px] font-medium text-[#4745B3] hover:bg-[#E0E4FA] cursor-pointer"
                      >
                        一键填入示例残稿体验
                      </button>

                      <div className="inline-flex rounded-xl bg-[#F2EFE9] p-0.5 text-[11px]">
                        <button
                          type="button"
                          onClick={() => setInputChannel("upload")}
                          className={cn(
                            "inline-flex items-center gap-1 rounded-lg px-2 py-0.5 cursor-pointer",
                            inputChannel === "upload" && "bg-white font-medium text-[#26231E] shadow-2xs"
                          )}
                        >
                          <FileUp className="h-3 w-3" />
                          上传文件
                        </button>
                        <button
                          type="button"
                          onClick={() => setInputChannel("paste")}
                          className={cn(
                            "inline-flex items-center gap-1 rounded-lg px-2 py-0.5 cursor-pointer",
                            inputChannel === "paste" && "bg-white font-medium text-[#26231E] shadow-2xs"
                          )}
                        >
                          <ClipboardPaste className="h-3 w-3" />
                          粘贴文本
                        </button>
                        <button
                          type="button"
                          onClick={() => setInputChannel("path")}
                          className={cn(
                            "inline-flex items-center gap-1 rounded-lg px-2 py-0.5 cursor-pointer",
                            inputChannel === "path" && "bg-white font-medium text-[#26231E] shadow-2xs"
                          )}
                        >
                          <FolderOpen className="h-3 w-3" />
                          本机路径
                        </button>
                      </div>
                    </div>
                  </div>

                  {inputChannel === "upload" && (
                    <div
                      onClick={() => fileInputRef.current?.click()}
                      className="flex flex-col items-center justify-center gap-1.5 rounded-xl border-2 border-dashed border-black/[0.1] bg-[#FAF9F6] py-6 text-center transition-colors hover:border-[#5654C7]/45 hover:bg-[#EEF0FC]/25 cursor-pointer"
                    >
                      <input
                        ref={fileInputRef}
                        type="file"
                        accept=".txt,.md"
                        multiple
                        onChange={handleFileSelect}
                        className="hidden"
                      />
                      <FileText className="h-6 w-6 text-[#5654C7]" />
                      <div className="text-xs font-medium text-[#26231E]">
                        {uploadedFiles.length > 0
                          ? `已选择 ${uploadedFiles.length} 个文件：${uploadedFiles
                              .slice(0, 3)
                              .map((f) => f.name)
                              .join("、")}`
                          : "点击选择或拖入未写完的 .txt / .md 原稿（可一次多选多个分章文件）"}
                      </div>
                      <div className="text-[11px] text-[#8E887E]">
                        自动识别「第X章 / Chapter X / ## 标题」分章，无章头长文按约 3,000 字智能切章
                      </div>
                    </div>
                  )}

                  {inputChannel === "paste" && (
                    <textarea
                      rows={6}
                      value={manuscriptText}
                      onChange={(e) => setManuscriptText(e.target.value)}
                      placeholder="直接粘贴已写的章节正文（含「第1章 …」「第2章 …」标题可自动精确拆章）…"
                      className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] p-3 text-xs leading-relaxed focus:border-[#5654C7] focus:outline-none"
                    />
                  )}

                  {inputChannel === "path" && (
                    <div className="space-y-1">
                      <input
                        value={manuscriptPath}
                        onChange={(e) => setManuscriptPath(e.target.value)}
                        placeholder="例如：D:\drafts\my_novel.txt 或分章文件夹 D:\drafts\chapters"
                        className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 font-mono text-xs focus:border-[#5654C7] focus:outline-none"
                      />
                      <p className="text-[11px] text-[#8E887E]">
                        提示：填写本机磁盘路径需配合右上角开启 `Live` 本地 FastAPI 后端读取磁盘。
                        {dataSourceMode !== "live" && "（当前处于离线模式，建议使用上方「上传文件」或「粘贴文本」）"}
                      </p>
                    </div>
                  )}

                  {/* Instant Chapter & Statistical Style Pre-Check */}
                  {livePreview && livePreview.chapters.length > 0 && (
                    <div className="rounded-xl border border-[#225B3A]/20 bg-[#E6F2EA]/50 px-3.5 py-2.5 text-xs space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2 font-medium text-[#225B3A]">
                        <span className="inline-flex items-center gap-1.5">
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          已识别 {livePreview.chapters.length} 个定稿章节（共{" "}
                          {livePreview.totalChars.toLocaleString()} 字）→ 将从第{" "}
                          {livePreview.chapters.length + 1} 章开始续写
                        </span>
                        <span className="font-mono text-[11px]">
                          视角：{livePreview.metrics.pov === "first" ? "第一人称「我」" : "第三人称"} · 引号{" "}
                          {livePreview.metrics.quote_style} · 均段长 {livePreview.metrics.avg_para_chars} 字
                        </span>
                      </div>
                      <div className="text-[11px] text-[#3B6E51] truncate">
                        章节预览：
                        {livePreview.chapters
                          .slice(0, 4)
                          .map((c) => `第${c.ch}章《${c.title}》`)
                          .join(" · ")}
                      </div>
                    </div>
                  )}

                  <div className="pt-1">
                    <label className="inline-flex items-center gap-2 text-xs text-[#4A453E] cursor-pointer">
                      <input
                        type="checkbox"
                        checked={attachOutlineToo}
                        onChange={(e) => setAttachOutlineToo(e.target.checked)}
                        className="rounded border-black/20"
                      />
                      <span>
                        同时附上我原有的后续提纲手稿（残稿 + 原提纲融合续写，冲突处自动以已写正文为准）
                      </span>
                    </label>
                  </div>
                </div>
              )}

              {/* Outline Input (shown when mode === 'outline' OR attachOutlineToo is checked) */}
              {(mode === "outline" || attachOutlineToo) && (
                <div className="space-y-2 rounded-2xl border border-black/[0.07] bg-white p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-[#26231E]">
                      {mode === "outline" ? "一、导入作者提纲或设定手稿" : "二、附加原提纲手稿（用于引导后续走向）"}
                    </span>
                    <button
                      type="button"
                      onClick={() => outlineFileRef.current?.click()}
                      className="inline-flex items-center gap-1 rounded-lg bg-[#F2EFE9] px-2.5 py-1 text-[11px] text-[#4A453E] hover:bg-[#E6E1D8] cursor-pointer"
                    >
                      <FileUp className="h-3 w-3" />
                      从 .txt/.md 文件读取
                    </button>
                    <input
                      ref={outlineFileRef}
                      type="file"
                      accept=".txt,.md"
                      onChange={handleOutlineFileSelect}
                      className="hidden"
                    />
                  </div>
                  <textarea
                    rows={4}
                    value={outlineText}
                    onChange={(e) => setOutlineText(e.target.value)}
                    placeholder="粘贴你的分章提纲、人物小传或后续剧情设想…"
                    className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] p-3 text-xs leading-relaxed focus:border-[#5654C7] focus:outline-none"
                  />
                </div>
              )}

              {/* Supplementary Continuation / Voice Prompt */}
              <div className="space-y-1">
                <label className="text-xs font-medium text-[#3B3730]">
                  补充续写走向或文风口吻要求（可选，对应 <code className="font-mono">--prompt</code>）
                </label>
                <input
                  value={prompt}
                  onChange={(e) => setPrompt(e.target.value)}
                  placeholder="例如：保持冷硬克制的短句悬疑感，第 8 章前揭晓火漆死因，不要加入超自然设定…"
                  className="w-full rounded-xl border border-black/[0.1] bg-white px-3 py-2 text-xs text-[#26231E] focus:border-[#5654C7] focus:outline-none"
                />
              </div>
            </>
          )}

          {/* 5-Stage Ingest Pipeline Progress Visualizer */}
          {runningStep !== null && (
            <div className="rounded-2xl border border-[#5654C7]/25 bg-[#EEF0FC]/60 p-4 space-y-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-[#353399]">
                <Loader2 className="h-4 w-4 animate-spin text-[#5654C7]" />
                <span>正在执行导入与记忆构建流水线…</span>
              </div>
              <div className="grid grid-cols-1 gap-1 sm:grid-cols-5">
                {IMPORT_STEPS.map((st, idx) => (
                  <div
                    key={st}
                    className={cn(
                      "rounded-lg px-2 py-1.5 text-[10.5px] leading-snug transition-all",
                      idx < runningStep
                        ? "bg-[#E6F2EA] text-[#225B3A] font-medium"
                        : idx === runningStep
                        ? "bg-[#5654C7] text-white font-medium"
                        : "bg-white/70 text-[#8E887E]"
                    )}
                  >
                    {idx + 1}. {st}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Footer Actions */}
        <div className="flex items-center justify-between border-t border-black/[0.06] bg-white px-6 py-3.5">
          <span className="text-[11px] text-[#8E887E]">
            {mode === "new"
              ? "创建后将先生成《世界圣经》与《全书粗纲》供你审阅把关"
              : "导入完成后将进入「续写接管审阅台（AWAIT_ONBOARD）」，确认无误再开始写下一章"}
          </span>
          <div className="flex items-center gap-2">
            <Button variant="outline" onClick={closeLauncher}>
              取消
            </Button>
            <Button
              disabled={
                runningStep !== null ||
                (mode === "new" && !idea.trim()) ||
                (mode === "continue" &&
                  uploadedFiles.length === 0 &&
                  !manuscriptText.trim() &&
                  !manuscriptPath.trim()) ||
                (mode === "outline" && !outlineText.trim() && !outlinePath.trim())
              }
              onClick={handleSubmit}
            >
              {mode === "new" ? "创建新书并生成世界圣经" : "开始导入并生成接管报告"}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
