/**
 * Client-side mirror of novelstudio/ingest.py (`parse_manuscript`) and
 * novelstudio/style.py (`analyze_metrics` & `pick_exemplars`).
 * Enables instant chapter/word-count preview on file drop AND full offline continuation experience.
 */

export interface ParsedChapterInput {
  ch: number;
  title: string;
  paragraphs: string[];
}

export interface StyleMetricsSnapshot {
  pov: "first" | "third";
  para_count: number;
  avg_para_chars: number;
  short_para_ratio: number;
  dialogue_ratio: number;
  avg_sent_chars: number;
  quote_style: "“”" | "「」";
}

export interface StyleExemplar {
  ch: number;
  kind: "dialogue" | "action" | "atmosphere";
  text: string;
}

const CHAPTER_HEAD_RE =
  /^\s*(?:#{1,4}\s*)?(?:第\s*([零〇一二两三四五六七八九十百千万0-9]+)\s*[章节回幕卷部篇]|[Cc][Hh][Aa][Pp][Tt][Ee][Rr]\s+(\d+))(?:[\s：:、·.\-—]+([^\n]{0,50}))?\s*$/;
const MD_H2_RE = /^\s*##\s+([^\n#]{1,50})\s*$/;
const BOOK_TITLE_RE = /^\s*(?:#\s*)?《([^》\n]{1,40})》\s*$/;

const QUOTE_RE = /“[^”]*”|「[^」]*」|『[^』]*』|‘[^’]*’|"[^"]*"/g;
const FP_IDIOM_RE = /(?:自我|忘我|敌我|你我|物我|大我|小我|故我|本我|超我|无我|唯我)/g;
const ACTION_RE = /[剑刀拳掌步冲退抓抬转身猛撞跑扣拔劈闪跃按推挡刺踢掠]/g;
const ATMOS_RE = /[雨风夜灯雾影冷光静雪烟月霜云星火暗寒潮暮晨]/;

function splitParagraphs(text: string): string[] {
  return (text || "")
    .split(/\r?\n+/)
    .map((ln) => ln.replace(/^[\s\u3000]+|[\s\u3000]+$/g, ""))
    .filter(Boolean);
}

function chunkParagraphs(paras: string[], chunkChars = 3000): ParsedChapterInput[] {
  const chapters: ParsedChapterInput[] = [];
  let buf: string[] = [];
  let size = 0;
  for (const p of paras) {
    if (buf.length > 0 && size + p.length > chunkChars && size >= Math.floor(chunkChars * 0.5)) {
      chapters.push({ ch: chapters.length + 1, title: `第${chapters.length + 1}节`, paragraphs: buf });
      buf = [];
      size = 0;
    }
    buf.push(p);
    size += p.length;
  }
  if (buf.length > 0) {
    chapters.push({ ch: chapters.length + 1, title: `第${chapters.length + 1}节`, paragraphs: buf });
  }
  return chapters;
}

export function parseManuscriptText(
  rawText: string,
  fallbackTitle = "未命名残稿"
): { bookTitle: string; chapters: ParsedChapterInput[]; totalChars: number } {
  let lines = (rawText || "").split(/\r?\n/);
  let bookTitle = fallbackTitle.replace(/\.(txt|md)$/i, "");

  const firstNonEmpty = lines.findIndex((ln) => ln.trim().length > 0);
  if (firstNonEmpty >= 0) {
    const bm = lines[firstNonEmpty].match(BOOK_TITLE_RE);
    if (bm) {
      bookTitle = bm[1].trim();
      lines = lines.slice(firstNonEmpty + 1);
    }
  }

  const heads: Array<{ lineNo: number; title: string }> = [];
  lines.forEach((ln, idx) => {
    const m = ln.match(CHAPTER_HEAD_RE);
    if (m) {
      heads.push({ lineNo: idx, title: (m[3] || "").trim() });
    }
  });

  if (heads.length === 0) {
    const mdHeads: Array<{ lineNo: number; title: string }> = [];
    lines.forEach((ln, idx) => {
      const m = ln.match(MD_H2_RE);
      if (m) mdHeads.push({ lineNo: idx, title: m[1].trim() });
    });
    if (mdHeads.length >= 2) {
      heads.push(...mdHeads);
    }
  }

  let chapters: ParsedChapterInput[] = [];
  if (heads.length > 0) {
    heads.forEach((h, i) => {
      const endNo = i + 1 < heads.length ? heads[i + 1].lineNo : lines.length;
      const paras = splitParagraphs(lines.slice(h.lineNo + 1, endNo).join("\n"));
      if (paras.length > 0) {
        chapters.push({
          ch: chapters.length + 1,
          title: h.title || `第${chapters.length + 1}章`,
          paragraphs: paras,
        });
      }
    });
  }

  if (chapters.length === 0) {
    const paras = splitParagraphs(lines.join("\n"));
    chapters = paras.length > 0 ? chunkParagraphs(paras, 2800) : [];
  }

  const totalChars = chapters.reduce(
    (sum, c) => sum + c.paragraphs.reduce((s, p) => s + p.length, 0),
    0
  );
  return { bookTitle, chapters, totalChars };
}

export function parseMultipleChapterFiles(
  files: Array<{ name: string; content: string }>
): { bookTitle: string; chapters: ParsedChapterInput[]; totalChars: number } {
  if (files.length === 1) {
    return parseManuscriptText(files[0].content, files[0].name);
  }

  const sorted = [...files].sort((a, b) => {
    const na = a.name.match(/(\d+)/);
    const nb = b.name.match(/(\d+)/);
    if (na && nb) return parseInt(na[1], 10) - parseInt(nb[1], 10);
    return a.name.localeCompare(b.name, "zh-CN");
  });

  const chapters: ParsedChapterInput[] = [];
  for (const f of sorted) {
    const lines = f.content.split(/\r?\n/);
    let title = f.name.replace(/\.(txt|md)$/i, "").replace(/^\d+[_\-\s.]*/, "");
    let startIdx = 0;
    for (let i = 0; i < lines.length; i++) {
      const ln = lines[i].trim();
      if (!ln) continue;
      const m = ln.match(CHAPTER_HEAD_RE) || ln.match(MD_H2_RE);
      if (m) {
        title = (m[m.length - 1] || title).trim();
        startIdx = i + 1;
      } else if (ln.startsWith("# ")) {
        title = ln.slice(2).trim();
        startIdx = i + 1;
      }
      break;
    }
    const paras = splitParagraphs(lines.slice(startIdx).join("\n"));
    if (paras.length > 0) {
      chapters.push({ ch: chapters.length + 1, title, paragraphs: paras });
    }
  }

  const totalChars = chapters.reduce(
    (sum, c) => sum + c.paragraphs.reduce((s, p) => s + p.length, 0),
    0
  );
  return { bookTitle: "导入分章原稿", chapters, totalChars };
}

function stripQuotes(text: string): string {
  return (text || "")
    .replace(QUOTE_RE, " ")
    .replace(/[“「『][^\n”」』]*$/, " ");
}

export function analyzeStyleMetrics(chapters: ParsedChapterInput[]): StyleMetricsSnapshot {
  const paras = chapters.flatMap((c) => c.paragraphs).filter(Boolean);
  if (paras.length === 0) {
    return {
      pov: "third",
      para_count: 0,
      avg_para_chars: 95,
      short_para_ratio: 0.32,
      dialogue_ratio: 0.28,
      avg_sent_chars: 22,
      quote_style: "“”",
    };
  }

  const full = paras.join("\n");
  let fpParas = 0;
  let tpParas = 0;
  let dlgParas = 0;
  let shortCount = 0;
  let totalChars = 0;

  for (const p of paras) {
    totalChars += p.length;
    if (p.length <= 45) shortCount++;
    const unq = stripQuotes(p).replace(FP_IDIOM_RE, "  ");
    if (unq.includes("我")) fpParas++;
    if (unq.includes("他") || unq.includes("她")) tpParas++;
    if (/[“「『"]/.test(p)) dlgParas++;
  }

  const isFirst = fpParas / paras.length >= 0.25 || (fpParas >= 2 && fpParas >= tpParas * 0.5);
  const sents = paras
    .flatMap((p) => p.split(/[。！？!?…]+/))
    .map((s) => s.trim())
    .filter((s) => s.length >= 2);
  const cjkQuotes = (full.match(/[「『]/g) || []).length;
  const cnQuotes = (full.match(/“/g) || []).length;

  return {
    pov: isFirst ? "first" : "third",
    para_count: paras.length,
    avg_para_chars: Math.round(totalChars / paras.length),
    short_para_ratio: Math.round((shortCount / paras.length) * 100) / 100,
    dialogue_ratio: Math.round((dlgParas / paras.length) * 100) / 100,
    avg_sent_chars: sents.length
      ? Math.round(sents.reduce((a, s) => a + s.length, 0) / sents.length)
      : 22,
    quote_style: cjkQuotes > cnQuotes ? "「」" : "“”",
  };
}

export function pickStyleExemplars(chapters: ParsedChapterInput[]): StyleExemplar[] {
  const out: StyleExemplar[] = [];
  const seenKinds = new Set<string>();
  const ordered = [...chapters].reverse();

  for (const ch of ordered) {
    for (const p of ch.paragraphs) {
      if (p.length < 40 || p.length > 240) continue;
      let kind: StyleExemplar["kind"] = "atmosphere";
      if (/[“「]/.test(p)) kind = "dialogue";
      else if ((p.match(ACTION_RE) || []).length >= 2) kind = "action";
      else if (ATMOS_RE.test(p)) kind = "atmosphere";

      if (!seenKinds.has(kind)) {
        seenKinds.add(kind);
        out.push({ ch: ch.ch, kind, text: p });
      }
      if (out.length >= 3) return out;
    }
  }
  return out;
}
