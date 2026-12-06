"use client";

import React, { useMemo, useRef, useState } from "react";
import {
  Feather,
  Sparkles,
  DatabaseZap,
  Globe,
  BookMarked,
  Upload,
  Play,
  Layers,
  CheckCircle2,
  AlertTriangle,
  Send,
  Trash2,
  BookmarkPlus,
  Loader2,
  Quote,
  Compass,
} from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";
import { ApiError } from "@/lib/apiClient";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { StyleAssetItem, StyleSandboxResult, StyleSourceKind } from "@/types/studio";
import { cn } from "@/lib/utils";

type WorkshopTab = "library" | "distill" | "current_book";
type DistillChannel = "author" | "local_rag" | "web";

const SAMPLE_SANDBOX_SCENES = [
  "雨夜的破败驿站里，两名昔日挚友在拔刀相向之前喝最后一碗冷酒",
  "审讯室白炽灯下，嫌疑人神色平静地递出不在场收据，侦探却注意到了他袖口的反常",
  "大军压境的孤城垛口，老将与年轻副将清点最后三百支羽箭",
];

const SOURCE_LABELS: Record<StyleSourceKind, { label: string; tone: "default" | "sage" | "amber" | "neutral" }> = {
  preset: { label: "内置名家精调", tone: "default" },
  author: { label: "名家骨相蒸馏", tone: "default" },
  local_rag: { label: "本地动态 RAG", tone: "sage" },
  web: { label: "联网书评+试读", tone: "amber" },
  manuscript: { label: "个人原稿沉淀", tone: "neutral" },
  hybrid: { label: "保设定换文笔融合", tone: "sage" },
  custom: { label: "自定义微调", tone: "neutral" },
};

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = String(reader.result || "");
      resolve(res.includes(",") ? res.split(",")[1] : res);
    };
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

export function StyleWorkshopView() {
  const {
    bookTitle,
    styleProfile,
    styleAssets,
    embedConfigured,
    dataSourceMode,
    mountStyleToCurrentBook,
    exportCurrentBookStyleToLibrary,
    deleteStyleAssetFromLibrary,
    distillAuthorToLibrary,
    distillLocalToLibrary,
    distillWebToLibrary,
    previewStyleInSandbox,
    reviseGlobalPlan,
  } = useStudioStore();

  const [tab, setTab] = useState<WorkshopTab>("library");
  const [filterKind, setFilterKind] = useState<"all" | "famous" | "local_rag" | "web" | "manuscript">("all");
  const [channel, setChannel] = useState<DistillChannel>("author");

  // Distill form states
  const [authorName, setAuthorName] = useState("");
  const [authorWork, setAuthorWork] = useState("");
  const [authorHint, setAuthorHint] = useState("");

  const [localMode, setLocalMode] = useState<"upload" | "paste" | "path">("upload");
  const [localFiles, setLocalFiles] = useState<Array<{ name: string; content: string; encoding?: "utf-8" | "base64" }>>([]);
  const [localRawText, setLocalRawText] = useState("");
  const [localSourcePath, setLocalSourcePath] = useState("");
  const [localTitle, setLocalTitle] = useState("");
  const [localMaxChunks, setLocalMaxChunks] = useState(100);
  const [localHint, setLocalHint] = useState("");

  const [webQuery, setWebQuery] = useState("");
  const [webUrls, setWebUrls] = useState("");
  const [webTitle, setWebTitle] = useState("");
  const [webHint, setWebHint] = useState("");

  const [distilling, setDistilling] = useState(false);
  const [distillGuideError, setDistillGuideError] = useState<{
    message: string;
    code?: string;
    fallback?: string[];
  } | null>(null);

  // Sandbox states
  const [sandboxTargetId, setSandboxTargetId] = useState<string>("__current__");
  const [sandboxScene, setSandboxScene] = useState(SAMPLE_SANDBOX_SCENES[0]);
  const [sandboxRunning, setSandboxRunning] = useState(false);
  const [sandboxResult, setSandboxResult] = useState<StyleSandboxResult | null>(null);

  // Current book revision & export states
  const [reviseInput, setReviseInput] = useState("");
  const [exportName, setExportName] = useState("");
  const localFileInputRef = useRef<HTMLInputElement | null>(null);

  const filteredAssets = useMemo(() => {
    return styleAssets.filter((a) => {
      if (filterKind === "all") return true;
      if (filterKind === "famous") return a.source_kind === "preset" || a.source_kind === "author";
      return a.source_kind === filterKind;
    });
  }, [styleAssets, filterKind]);

  const handleLocalFilePick = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const fl = e.target.files;
    if (!fl || fl.length === 0) return;
    const loaded: Array<{ name: string; content: string; encoding?: "utf-8" | "base64" }> = [];
    for (const f of Array.from(fl)) {
      if (f.name.toLowerCase().endsWith(".epub")) {
        const b64 = await fileToBase64(f);
        loaded.push({ name: f.name, content: b64, encoding: "base64" });
      } else {
        const txt = await f.text();
        loaded.push({ name: f.name, content: txt, encoding: "utf-8" });
      }
    }
    setLocalFiles(loaded);
    if (!localTitle && loaded.length === 1) {
      setLocalTitle(`${loaded[0].name.replace(/\.(txt|md|epub)$/i, "")} · 蒸馏文风`);
    }
  };

  const handleRunDistill = async () => {
    setDistilling(true);
    setDistillGuideError(null);
    try {
      let created: StyleAssetItem;
      if (channel === "author") {
        created = await distillAuthorToLibrary({
          author: authorName,
          work: authorWork,
          extraHint: authorHint,
        });
      } else if (channel === "local_rag") {
        created = await distillLocalToLibrary({
          files: localMode === "upload" ? localFiles : [],
          rawText: localMode === "paste" ? localRawText : "",
          sourcePath: localMode === "path" ? localSourcePath : "",
          title: localTitle,
          extraHint: localHint,
          maxChunks: localMaxChunks,
        });
      } else {
        created = await distillWebToLibrary({
          query: webQuery,
          urls: webUrls,
          cardName: webTitle,
          extraHint: webHint,
        });
      }
      setSandboxTargetId(created.id);
      setTab("library");
    } catch (err) {
      if (err instanceof ApiError) {
        setDistillGuideError({
          message: err.message,
          code: err.code,
          fallback: err.fallback,
        });
      } else {
        setDistillGuideError({ message: (err as Error).message || "蒸馏失败，请检查输入或配置" });
      }
    } finally {
      setDistilling(false);
    }
  };

  const handleRunSandbox = async (overrideAssetId?: string) => {
    const target = overrideAssetId ?? sandboxTargetId;
    if (overrideAssetId) setSandboxTargetId(overrideAssetId);
    setSandboxRunning(true);
    try {
      const res = await previewStyleInSandbox({
        scenePrompt: sandboxScene,
        assetId: target === "__current__" ? undefined : target,
        useCurrentBook: target === "__current__",
      });
      setSandboxResult(res);
    } catch (err) {
      setDistillGuideError({ message: (err as Error).message });
    } finally {
      setSandboxRunning(false);
    }
  };

  return (
    <div className="flex h-full flex-col overflow-y-auto bg-[#FCFBF9] px-7 py-6 select-text">
      <div className="mx-auto w-full max-w-6xl space-y-5 pb-16">
        {/* Top Header */}
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-black/[0.06] pb-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="default">文风工坊 · 跨书资产库与双层蒸馏</Badge>
              <Badge variant="sage">
                《{bookTitle}》当前：{styleProfile.assetName || "原稿/本书自蒸馏档案"}
              </Badge>
              {styleProfile.ragEnabled && (
                <Badge variant="amber">动态向量 RAG 已启用</Badge>
              )}
            </div>
            <h1 className="mt-1.5 font-serif text-2xl font-bold text-[#26231E]">
              文风蒸馏与模仿工作台
            </h1>
            <p className="mt-0.5 text-xs text-[#6E685F]">
              统一支持名家骨相蒸馏、本地长篇 `.txt/.md/.epub` 动态向量 RAG、联网提取及残稿风格双向沉淀；同时驱动 Architect 章法与 Writer 行文
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              value={exportName}
              onChange={(e) => setExportName(e.target.value)}
              placeholder={`沉淀卡名（默认：个人文风·《${bookTitle}》）`}
              className="w-56 rounded-xl border border-black/[0.1] bg-white px-2.5 py-1.5 text-xs text-[#26231E] focus:border-[#5654C7] focus:outline-none"
            />
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                exportCurrentBookStyleToLibrary(exportName);
                setExportName("");
              }}
            >
              <BookmarkPlus className="h-3.5 w-3.5 text-[#5654C7]" />
              沉淀本书文风至全局库
            </Button>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex rounded-2xl border border-black/[0.06] bg-[#F2EFE9]/80 p-1">
            <button
              onClick={() => setTab("library")}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-semibold transition-all cursor-pointer",
                tab === "library" ? "bg-white text-[#26231E] shadow-xs" : "text-[#6E685F] hover:text-[#26231E]"
              )}
            >
              <BookMarked className="h-3.5 w-3.5 text-[#5654C7]" />
              全局文风资产库（{styleAssets.length}）
            </button>
            <button
              onClick={() => {
                setTab("distill");
                setDistillGuideError(null);
              }}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-semibold transition-all cursor-pointer",
                tab === "distill" ? "bg-white text-[#26231E] shadow-xs" : "text-[#6E685F] hover:text-[#26231E]"
              )}
            >
              <Sparkles className="h-3.5 w-3.5 text-[#5654C7]" />
              新建文风蒸馏（三通道）
            </button>
            <button
              onClick={() => setTab("current_book")}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-semibold transition-all cursor-pointer",
                tab === "current_book" ? "bg-white text-[#26231E] shadow-xs" : "text-[#6E685F] hover:text-[#26231E]"
              )}
            >
              <Feather className="h-3.5 w-3.5 text-[#5654C7]" />
              《{bookTitle}》当前生效档案与角色口吻
            </button>
          </div>

          {tab === "library" && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              {(
                [
                  ["all", "全部"],
                  ["famous", "名家预设/蒸馏"],
                  ["local_rag", "本地动态 RAG"],
                  ["web", "联网提取"],
                  ["manuscript", "个人原稿沉淀"],
                ] as const
              ).map(([k, label]) => (
                <button
                  key={k}
                  onClick={() => setFilterKind(k)}
                  className={cn(
                    "rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors cursor-pointer",
                    filterKind === k
                      ? "bg-[#5654C7] text-white"
                      : "bg-white border border-black/[0.07] text-[#5C574F] hover:border-[#5654C7]/35"
                  )}
                >
                  {label}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Main 12-Col Grid: Left 8 Cols (Tab Content) + Right 4 Cols (Always-Ready 200-Char Trial Sandbox) */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="lg:col-span-8 space-y-4">
            {/* TAB 1: GLOBAL STYLE ASSET LIBRARY */}
            {tab === "library" && (
              <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
                {filteredAssets.map((asset) => {
                  const badgeMeta = SOURCE_LABELS[asset.source_kind] || SOURCE_LABELS.custom;
                  const isMounted = styleProfile.assetId === asset.id;
                  const m = asset.card.metrics;
                  return (
                    <div
                      key={asset.id}
                      className={cn(
                        "flex flex-col justify-between rounded-2xl border bg-white p-4 shadow-2xs transition-all",
                        isMounted
                          ? "border-[#5654C7] ring-2 ring-[#5654C7]/15"
                          : "border-black/[0.07] hover:border-[#5654C7]/35"
                      )}
                    >
                      <div className="space-y-2.5">
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant={badgeMeta.tone}>{badgeMeta.label}</Badge>
                            {asset.rag_enabled && (
                              <Badge variant="sage">{asset.chunk_count} 段向量锚点</Badge>
                            )}
                            {isMounted && <Badge variant="default">当前已挂载</Badge>}
                          </div>
                          {asset.source_kind !== "preset" && (
                            <button
                              onClick={() => deleteStyleAssetFromLibrary(asset.id)}
                              title="删除此文风卡"
                              className="rounded-lg p-1 text-[#9E988E] hover:bg-[#FCEBEC] hover:text-[#98323B] cursor-pointer"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </div>

                        <div>
                          <h3 className="font-serif text-base font-bold text-[#26231E]">
                            {asset.name}
                          </h3>
                          <div className="text-[11px] text-[#8E887E] truncate">{asset.source_ref}</div>
                        </div>

                        {/* Hard Metrics Bar */}
                        <div className="flex flex-wrap items-center gap-2 rounded-xl bg-[#FAF9F6] px-2.5 py-1.5 font-mono text-[10.5px] text-[#5C574F]">
                          <span>{m.pov === "first" ? "第一人称" : "第三人称"}</span>
                          <span>·</span>
                          <span>引号 {m.quote_style}</span>
                          <span>·</span>
                          <span>均段 {Math.round(m.avg_para_chars)} 字</span>
                          <span>·</span>
                          <span>短段 {Math.round(m.short_para_ratio * 100)}%</span>
                        </div>

                        <p className="text-xs leading-relaxed text-[#4A453E] line-clamp-3">
                          <strong className="text-[#26231E]">行文腔调：</strong>
                          {asset.card.narrative_voice}
                        </p>
                        {asset.card.structural_craft && (
                          <p className="text-[11.5px] leading-relaxed text-[#5C574F] line-clamp-2">
                            <strong className="text-[#353399]">章法节拍：</strong>
                            {asset.card.structural_craft}
                          </p>
                        )}

                        <div className="flex flex-wrap gap-1">
                          {asset.tags.slice(0, 4).map((t) => (
                            <span
                              key={t}
                              className="rounded-md bg-[#F2EFE9] px-2 py-0.5 text-[10px] text-[#5C574F]"
                            >
                              {t}
                            </span>
                          ))}
                        </div>
                      </div>

                      {/* Card Footer Actions */}
                      <div className="mt-3.5 flex flex-wrap items-center gap-1.5 border-t border-black/[0.05] pt-3">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => handleRunSandbox(asset.id)}
                          className="text-[11px] h-7 px-2.5"
                        >
                          <Play className="h-3 w-3 text-[#5654C7]" />
                          试写 200 字
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => mountStyleToCurrentBook(asset.id, false)}
                          className="text-[11px] h-7 px-2.5"
                        >
                          整卡挂载
                        </Button>
                        <Button
                          size="sm"
                          onClick={() => mountStyleToCurrentBook(asset.id, true)}
                          className="text-[11px] h-7 px-2.5"
                          title="保留当前小说的人称、引号与既有角色口吻，仅用此文风卡升级行文修辞与章法节奏"
                        >
                          <Layers className="h-3 w-3" />
                          保设定换文笔融合
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {/* TAB 2: THREE-CHANNEL DISTILLATION */}
            {tab === "distill" && (
              <div className="rounded-2xl border border-black/[0.07] bg-white p-5 shadow-2xs space-y-4">
                {/* 3 Channel Cards */}
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                  <button
                    type="button"
                    onClick={() => {
                      setChannel("author");
                      setDistillGuideError(null);
                    }}
                    className={cn(
                      "flex flex-col items-start gap-1 rounded-2xl border p-3 text-left transition-all cursor-pointer",
                      channel === "author"
                        ? "border-[#5654C7] bg-[#EEF0FC]/50 ring-2 ring-[#5654C7]/15"
                        : "border-black/[0.07] hover:bg-[#FAF9F6]"
                    )}
                  >
                    <Sparkles className="h-4 w-4 text-[#5654C7]" />
                    <div className="text-xs font-semibold text-[#26231E]">通道 A · 知名作家蒸馏</div>
                    <div className="text-[11px] text-[#6E685F] leading-snug">
                      唤醒预训练语料记忆（带熟知度自检与防玩梗约束）
                    </div>
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setChannel("local_rag");
                      setDistillGuideError(null);
                    }}
                    className={cn(
                      "flex flex-col items-start gap-1 rounded-2xl border p-3 text-left transition-all cursor-pointer",
                      channel === "local_rag"
                        ? "border-[#5654C7] bg-[#EEF0FC]/50 ring-2 ring-[#5654C7]/15"
                        : "border-black/[0.07] hover:bg-[#FAF9F6]"
                    )}
                  >
                    <DatabaseZap className="h-4 w-4 text-[#225B3A]" />
                    <div className="text-xs font-semibold text-[#26231E]">通道 B · 本地语料动态 RAG</div>
                    <div className="text-[11px] text-[#6E685F] leading-snug">
                      支持 `.txt/.md/.epub` 分层脱敏 + 云端 Embedding 建库
                    </div>
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setChannel("web");
                      setDistillGuideError(null);
                    }}
                    className={cn(
                      "flex flex-col items-start gap-1 rounded-2xl border p-3 text-left transition-all cursor-pointer",
                      channel === "web"
                        ? "border-[#5654C7] bg-[#EEF0FC]/50 ring-2 ring-[#5654C7]/15"
                        : "border-black/[0.07] hover:bg-[#FAF9F6]"
                    )}
                  >
                    <Globe className="h-4 w-4 text-[#D97706]" />
                    <div className="text-xs font-semibold text-[#26231E]">通道 C · 联网搜索与网页读取</div>
                    <div className="text-[11px] text-[#6E685F] leading-snug">
                      聚合公开书评试读 + 指定公开免费章节 URL 抓取
                    </div>
                  </button>
                </div>

                {/* Guided Fallback Alert (e.g., Unfamiliar Author or VIP Paywall) */}
                {distillGuideError && (
                  <div className="rounded-2xl border border-[#D97706]/35 bg-[#FEF5E7] p-4 space-y-2.5 text-xs">
                    <div className="flex items-start gap-2 text-[#9A5B13]">
                      <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                      <div className="space-y-1">
                        <div className="font-semibold">安全拦截与通道切换建议</div>
                        <p className="leading-relaxed">{distillGuideError.message}</p>
                      </div>
                    </div>
                    {distillGuideError.fallback && distillGuideError.fallback.length > 0 && (
                      <div className="flex flex-wrap gap-2 pl-6">
                        {distillGuideError.fallback.includes("local_rag") && (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => {
                              setChannel("local_rag");
                              if (authorName && !localTitle) setLocalTitle(`${authorName} · 样章蒸馏风`);
                              setDistillGuideError(null);
                            }}
                          >
                            切换至「通道 B · 本地语料 RAG 上传」
                          </Button>
                        )}
                        {distillGuideError.fallback.includes("web") && (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => {
                              setChannel("web");
                              if (authorName && !webQuery) setWebQuery(`${authorName} ${authorWork}`.trim());
                              setDistillGuideError(null);
                            }}
                          >
                            切换至「通道 C · 联网搜索蒸馏」
                          </Button>
                        )}
                      </div>
                    )}
                  </div>
                )}

                {/* Channel A Form */}
                {channel === "author" && (
                  <div className="space-y-3">
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div className="space-y-1">
                        <label className="text-xs font-medium text-[#3B3730]">目标知名作家姓名 *</label>
                        <input
                          value={authorName}
                          onChange={(e) => setAuthorName(e.target.value)}
                          placeholder="例如：猫腻、爱潜水的乌贼、马伯庸、张爱玲…"
                          className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-medium text-[#3B3730]">
                          指定代表作或创作时期（可选，强烈推荐）
                        </label>
                        <input
                          value={authorWork}
                          onChange={(e) => setAuthorWork(e.target.value)}
                          placeholder="例如：《诡秘之主》时期 / 《长安的荔枝》"
                          className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
                        />
                      </div>
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs font-medium text-[#3B3730]">补充模仿侧重点（可选）</label>
                      <input
                        value={authorHint}
                        onChange={(e) => setAuthorHint(e.target.value)}
                        placeholder="例如：重点提取他写朝堂暗流试探的台词张力，不要过多景色铺陈…"
                        className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
                      />
                    </div>
                  </div>
                )}

                {/* Channel B Form */}
                {channel === "local_rag" && (
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[#FAF9F6] px-3 py-2 text-[11px] text-[#5C574F]">
                      <span>
                        向量检索状态：
                        {dataSourceMode === "live" ? (
                          embedConfigured ? (
                            <strong className="text-[#225B3A]"> 已连通 .env 云端 EMBED_* 服务</strong>
                          ) : (
                            <strong className="text-[#9A5B13]">
                              {" "}
                              待配置 .env 中的 EMBED_API_KEY / EMBED_BASE_URL / EMBED_MODEL_ID
                            </strong>
                          )
                        ) : (
                          <strong className="text-[#5654C7]"> 离线演示模式（连接 Live 后端可启用真实云端 Embedding）</strong>
                        )}
                      </span>
                      <div className="inline-flex rounded-lg bg-[#EBE7DF] p-0.5">
                        {(
                          [
                            ["upload", "上传文件"],
                            ["paste", "粘贴样章"],
                            ["path", "本机路径"],
                          ] as const
                        ).map(([mKey, mLbl]) => (
                          <button
                            key={mKey}
                            type="button"
                            onClick={() => setLocalMode(mKey)}
                            className={cn(
                              "rounded-md px-2 py-0.5 text-[11px] cursor-pointer",
                              localMode === mKey && "bg-white font-medium text-[#26231E] shadow-2xs"
                            )}
                          >
                            {mLbl}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <div className="sm:col-span-2 space-y-1">
                        <label className="text-xs font-medium text-[#3B3730]">生成的文风卡名称</label>
                        <input
                          value={localTitle}
                          onChange={(e) => setLocalTitle(e.target.value)}
                          placeholder="例如：道诡异仙 · 民俗克系癫狂风"
                          className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-medium text-[#3B3730]">分层抽样向量片段数</label>
                        <input
                          type="number"
                          min={20}
                          max={150}
                          value={localMaxChunks}
                          onChange={(e) => setLocalMaxChunks(Math.min(150, Math.max(20, Number(e.target.value || 100))))}
                          className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 font-mono text-xs focus:border-[#5654C7] focus:outline-none"
                        />
                      </div>
                    </div>

                    {localMode === "upload" && (
                      <div
                        onClick={() => localFileInputRef.current?.click()}
                        className="flex flex-col items-center justify-center gap-1.5 rounded-xl border-2 border-dashed border-black/[0.1] bg-[#FAF9F6] py-6 text-center hover:border-[#5654C7]/45 cursor-pointer"
                      >
                        <input
                          ref={localFileInputRef}
                          type="file"
                          accept=".txt,.md,.epub"
                          multiple
                          onChange={handleLocalFilePick}
                          className="hidden"
                        />
                        <Upload className="h-5 w-5 text-[#5654C7]" />
                        <div className="text-xs font-medium text-[#26231E]">
                          {localFiles.length > 0
                            ? `已载入 ${localFiles.length} 个文件：${localFiles.map((f) => f.name).join("、")}`
                            : "点击选择本地小说全本或样章（支持 .txt / .md / .epub 电子书）"}
                        </div>
                        <div className="text-[11px] text-[#8E887E]">
                          自动在首/中/后三段按 5 类场景（对话/打斗/氛围/心理/钩子）初筛高质感片段并做 LLM 专名脱敏
                        </div>
                      </div>
                    )}

                    {localMode === "paste" && (
                      <textarea
                        rows={5}
                        value={localRawText}
                        onChange={(e) => setLocalRawText(e.target.value)}
                        placeholder="粘贴新网文或文学作品的代表性章节正文（建议至少 1,500–10,000 字，涵盖对话、动作与环境描写）…"
                        className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] p-3 text-xs leading-relaxed focus:border-[#5654C7] focus:outline-none"
                      />
                    )}

                    {localMode === "path" && (
                      <input
                        value={localSourcePath}
                        onChange={(e) => setLocalSourcePath(e.target.value)}
                        placeholder="例如：D:\books\new_webnovel.epub 或 D:\books\sample.txt"
                        className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 font-mono text-xs focus:border-[#5654C7] focus:outline-none"
                      />
                    )}

                    <input
                      value={localHint}
                      onChange={(e) => setLocalHint(e.target.value)}
                      placeholder="补充偏好（可选）：例如重点学习其快节奏副本开局与冷面吐槽感…"
                      className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
                    />
                  </div>
                )}

                {/* Channel C Form */}
                {channel === "web" && (
                  <div className="space-y-3">
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div className="space-y-1">
                        <label className="text-xs font-medium text-[#3B3730]">
                          搜索新书名 / 作者关键词（调用 SEARCH_API_KEY 聚合公开书评与试读）
                        </label>
                        <input
                          value={webQuery}
                          onChange={(e) => setWebQuery(e.target.value)}
                          placeholder="例如：十日终焉 杀虫队队员"
                          className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-medium text-[#3B3730]">文风卡显示名称（可选）</label>
                        <input
                          value={webTitle}
                          onChange={(e) => setWebTitle(e.target.value)}
                          placeholder="留空自动按书名生成"
                          className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
                        />
                      </div>
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-medium text-[#3B3730]">
                        公开可读的免费试读章 / 专栏文章 URL（可选，每行一个，遇 VIP 付费墙将安全跳过并提示）
                      </label>
                      <textarea
                        rows={3}
                        value={webUrls}
                        onChange={(e) => setWebUrls(e.target.value)}
                        placeholder={"https://example.com/public-chapter-1\nhttps://example.com/public-chapter-2"}
                        className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] p-3 font-mono text-xs focus:border-[#5654C7] focus:outline-none"
                      />
                    </div>

                    <input
                      value={webHint}
                      onChange={(e) => setWebHint(e.target.value)}
                      placeholder="补充要求（可选）：例如侧重提取其智斗规则解说的节奏…"
                      className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
                    />
                  </div>
                )}

                <div className="flex items-center justify-end border-t border-black/[0.06] pt-3">
                  <Button
                    disabled={
                      distilling ||
                      (channel === "author" && !authorName.trim()) ||
                      (channel === "local_rag" &&
                        ((localMode === "upload" && localFiles.length === 0) ||
                          (localMode === "paste" && !localRawText.trim()) ||
                          (localMode === "path" && !localSourcePath.trim()))) ||
                      (channel === "web" && !webQuery.trim() && !webUrls.trim())
                    }
                    onClick={handleRunDistill}
                  >
                    {distilling ? (
                      <>
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        正在执行专名脱敏与文风蒸馏…
                      </>
                    ) : (
                      <>
                        <Sparkles className="h-3.5 w-3.5" />
                        开始蒸馏并存入全局文风资产库
                      </>
                    )}
                  </Button>
                </div>
              </div>
            )}

            {/* TAB 3: CURRENT BOOK ACTIVE STYLE & CHARACTER VOICES */}
            {tab === "current_book" && (
              <div className="space-y-4">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <div className="rounded-2xl border border-black/[0.07] bg-white p-4">
                    <div className="text-[11px] text-[#8E887E]">叙事视角与标点</div>
                    <div className="mt-1 text-xs font-semibold text-[#26231E]">
                      {styleProfile.pov.split("（")[0]} · {styleProfile.quoteStyle}
                    </div>
                  </div>
                  <div className="rounded-2xl border border-black/[0.07] bg-white p-4">
                    <div className="text-[11px] text-[#8E887E]">目标均段长 / 短段率</div>
                    <div className="mt-1 font-mono text-xs font-semibold text-[#26231E]">
                      {styleProfile.avgParaChars} 字 · 短段 {Math.round(styleProfile.shortParaRatio * 100)}%
                    </div>
                  </div>
                  <div className="rounded-2xl border border-black/[0.07] bg-white p-4">
                    <div className="text-[11px] text-[#8E887E]">阻塞级禁用违和词</div>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {styleProfile.bannedWords.map((w) => (
                        <Badge key={w} variant="rose" className="text-[10px] py-0">
                          禁：{w}
                        </Badge>
                      ))}
                    </div>
                  </div>
                </div>

                {/* Dual-Layer Rules */}
                <div className="rounded-2xl border border-black/[0.07] bg-white p-5 space-y-3 text-xs">
                  <div>
                    <span className="font-semibold text-[#26231E]">行文层 · 叙述腔调（驱动 Writer）：</span>
                    <span className="text-[#4A453E] leading-relaxed">{styleProfile.narrativeVoice}</span>
                  </div>
                  <div>
                    <span className="font-semibold text-[#26231E]">行文层 · 段落呼吸：</span>
                    <span className="text-[#4A453E] leading-relaxed">{styleProfile.pacingHabit}</span>
                  </div>
                  {styleProfile.structuralCraft && (
                    <div className="rounded-xl bg-[#EEF0FC]/45 p-3 border border-[#5654C7]/15">
                      <span className="inline-flex items-center gap-1 font-semibold text-[#353399]">
                        <Compass className="h-3.5 w-3.5" />
                        章法层 · 叙事结构与节拍习惯（驱动 Architect 粗纲/细纲）：
                      </span>
                      <p className="mt-1 text-[#3B3730] leading-relaxed">{styleProfile.structuralCraft}</p>
                    </div>
                  )}
                </div>

                {/* Character Voices */}
                <div className="rounded-2xl border border-black/[0.07] bg-white p-5 space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-semibold text-[#26231E]">
                      本书角色专属说话口吻卡（{styleProfile.characterVoices.length} 人）
                    </h3>
                    <span className="text-[11px] text-[#8E887E]">
                      明显违背口吻将由 editorial:voice 识别并修订
                    </span>
                  </div>
                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                    {styleProfile.characterVoices.map((cv) => (
                      <div key={cv.entity} className="rounded-xl border border-black/[0.05] bg-[#FAF9F6] p-3 text-xs">
                        <div className="flex items-center justify-between mb-1">
                          <span className="font-serif font-bold text-[#26231E]">{cv.name}</span>
                          <span className="font-mono text-[10px] text-[#8E887E]">{cv.entity}</span>
                        </div>
                        <p className="text-[11.5px] leading-relaxed text-[#5C574F]">{cv.voice}</p>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Natural Language Tweak Bar */}
                <div className="rounded-2xl border border-[#5654C7]/20 bg-white p-4 shadow-2xs space-y-2">
                  <div className="text-xs font-medium text-[#3B3730]">
                    单书文风自然语言精修（仅更新《{bookTitle}》快照，不污染全局母卡）
                  </div>
                  <div className="flex gap-2">
                    <input
                      value={reviseInput}
                      onChange={(e) => setReviseInput(e.target.value)}
                      placeholder="例如：把整体叙述再收冷硬一点，主角说话每句不超过十二个字，增加『邪魅一笑』为禁词…"
                      className="flex-1 rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-3 py-2 text-xs focus:border-[#5654C7] focus:outline-none"
                    />
                    <Button
                      onClick={() => {
                        if (!reviseInput.trim()) return;
                        reviseGlobalPlan("style", reviseInput);
                        setReviseInput("");
                      }}
                    >
                      <Send className="h-3.5 w-3.5" />
                      微调本书档案
                    </Button>
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Right 4 Cols: 200-Char Style Trial Sandbox */}
          <div className="lg:col-span-4">
            <div className="sticky top-2 rounded-2xl border border-[#5654C7]/20 bg-white p-4 shadow-xs space-y-3.5">
              <div className="flex items-center justify-between">
                <h3 className="inline-flex items-center gap-1.5 font-serif text-sm font-bold text-[#26231E]">
                  <Play className="h-3.5 w-3.5 text-[#5654C7]" />
                  200 字场景试写沙盒
                </h3>
                <Badge variant="neutral">开书前验味</Badge>
              </div>

              <div className="space-y-1">
                <label className="text-[11px] font-medium text-[#6E685F]">选择待验证的文风对象</label>
                <select
                  value={sandboxTargetId}
                  onChange={(e) => setSandboxTargetId(e.target.value)}
                  className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] px-2.5 py-1.5 text-xs text-[#26231E] focus:border-[#5654C7] focus:outline-none"
                >
                  <option value="__current__">
                    《{bookTitle}》当前生效文风（{styleProfile.assetName || "本书档案"}）
                  </option>
                  {styleAssets.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name} {a.rag_enabled ? `[RAG:${a.chunk_count}]` : ""}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <label className="text-[11px] font-medium text-[#6E685F]">一句话测试场景</label>
                <textarea
                  rows={3}
                  value={sandboxScene}
                  onChange={(e) => setSandboxScene(e.target.value)}
                  className="w-full rounded-xl border border-black/[0.1] bg-[#FAF9F6] p-2.5 text-xs leading-relaxed focus:border-[#5654C7] focus:outline-none"
                />
                <div className="flex flex-wrap gap-1">
                  {SAMPLE_SANDBOX_SCENES.map((sc, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => setSandboxScene(sc)}
                      className="rounded-md bg-[#F2EFE9] px-2 py-0.5 text-[10px] text-[#5C574F] hover:text-[#26231E] cursor-pointer"
                    >
                      示例场景 {i + 1}
                    </button>
                  ))}
                </div>
              </div>

              <Button
                className="w-full"
                size="sm"
                disabled={sandboxRunning}
                onClick={() => handleRunSandbox()}
              >
                {sandboxRunning ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    正在按文风锚点试写…
                  </>
                ) : (
                  <>
                    <Play className="h-3.5 w-3.5" />
                    生成 200 字文风试写预览
                  </>
                )}
              </Button>

              {sandboxResult && (
                <div className="space-y-2.5 border-t border-black/[0.06] pt-3">
                  <div className="rounded-xl bg-[#FAF9F6] p-3 border border-black/[0.05] space-y-2">
                    {sandboxResult.paragraphs.map((p, idx) => (
                      <p key={idx} className="literary-prose text-xs leading-relaxed text-[#26231E]">
                        {p}
                      </p>
                    ))}
                  </div>

                  {sandboxResult.craft_note && (
                    <div className="flex items-start gap-1.5 text-[11px] text-[#225B3A] bg-[#E6F2EA]/60 rounded-lg px-2.5 py-1.5">
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                      <span>{sandboxResult.craft_note}</span>
                    </div>
                  )}

                  <div className="rounded-lg bg-[#F2EFE9]/70 px-2.5 py-1.5 font-mono text-[10.5px] text-[#5C574F]">
                    实测：视角 {sandboxResult.actual_metrics.pov === "first" ? "第一人称" : "第三人称"} · 均段{" "}
                    {sandboxResult.actual_metrics.avg_para_chars} 字（目标{" "}
                    {sandboxResult.target_metrics.avg_para_chars || "--"} 字）
                  </div>

                  {sandboxResult.used_exemplars?.length > 0 && (
                    <div className="space-y-1">
                      <div className="text-[10.5px] font-semibold text-[#8E887E]">
                        本次试写召回的脱敏参考锚点：
                      </div>
                      {sandboxResult.used_exemplars.slice(0, 2).map((ex, idx) => (
                        <div
                          key={idx}
                          className="rounded-lg bg-[#FCFBF9] border border-black/[0.05] px-2.5 py-1.5 text-[10.5px] text-[#6E685F] line-clamp-3"
                        >
                          <Quote className="mr-1 inline h-2.5 w-2.5 text-[#5654C7]" />
                          {ex.text}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
