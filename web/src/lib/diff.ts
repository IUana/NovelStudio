import { Paragraph } from "@/types/studio";

export interface InlineDiffToken {
  kind: "equal" | "change";
  id: string;
  oldText: string;
  newText: string;
}

export interface ParagraphDiffRow {
  pid: string;
  scene: string | null;
  op: "same" | "changed" | "added" | "removed";
  oldText: string | null;
  newText: string | null;
  tokens: InlineDiffToken[];
}

/**
 * Segment Chinese literary prose into fine-grained clauses/phrases so inline diffs
 * read naturally like an editor's redline rather than chaotic single-character noise.
 */
function segmentChineseClauses(text: string): string[] {
  if (!text) return [];
  // Split into clauses keeping trailing punctuation attached
  const rawClauses = text.match(/[^，。！？；：、“”‘’（）《》—…\n]+[，。！？；：、“”‘’（）《》—…\n]*/g);
  if (!rawClauses) return [text];

  // Further split long clauses (> 16 chars) into 4-char chunks only when needed
  const out: string[] = [];
  for (const c of rawClauses) {
    if (c.length <= 18) {
      out.push(c);
    } else {
      // Sub-segment by common grammatical particles while preserving exact text
      const parts = c.match(/[\s\S]{1,6}?[的了着过与在把被向往从却便才又也还只]|[\s\S]{1,8}/g) || [c];
      out.push(...parts);
    }
  }
  return out;
}

/**
 * Compute LCS-based clause/phrase inline diff inside a changed paragraph,
 * merging adjacent delete/insert operations into unified interactive hunks.
 */
export function computeInlineTokens(pid: string, oldText: string, newText: string): InlineDiffToken[] {
  if (oldText === newText) {
    return [{ kind: "equal", id: `${pid}-eq-0`, oldText, newText }];
  }

  const a = segmentChineseClauses(oldText);
  const b = segmentChineseClauses(newText);
  const m = a.length;
  const n = b.length;

  const dp: number[][] = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      if (a[i] === b[j]) {
        dp[i][j] = 1 + dp[i + 1][j + 1];
      } else {
        dp[i][j] = Math.max(dp[i + 1][j], dp[i][j + 1]);
      }
    }
  }

  type RawOp = { type: "eq" | "del" | "add"; text: string };
  const ops: RawOp[] = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      ops.push({ type: "eq", text: a[i] });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      ops.push({ type: "del", text: a[i] });
      i++;
    } else {
      ops.push({ type: "add", text: b[j] });
      j++;
    }
  }
  while (i < m) ops.push({ type: "del", text: a[i++] });
  while (j < n) ops.push({ type: "add", text: b[j++] });

  // Merge adjacent eq or adjacent del+add into clean InlineDiffTokens
  const tokens: InlineDiffToken[] = [];
  let hunkIdx = 0;
  let eqIdx = 0;

  let cursor = 0;
  while (cursor < ops.length) {
    if (ops[cursor].type === "eq") {
      let eqBuf = "";
      while (cursor < ops.length && ops[cursor].type === "eq") {
        eqBuf += ops[cursor].text;
        cursor++;
      }
      tokens.push({
        kind: "equal",
        id: `${pid}::eq-${eqIdx++}`,
        oldText: eqBuf,
        newText: eqBuf,
      });
    } else {
      let delBuf = "";
      let addBuf = "";
      while (cursor < ops.length && ops[cursor].type !== "eq") {
        if (ops[cursor].type === "del") delBuf += ops[cursor].text;
        else addBuf += ops[cursor].text;
        cursor++;
      }
      // Trim shared prefix/suffix inside a hunk for surgical highlight precision
      let prefixLen = 0;
      const minLen = Math.min(delBuf.length, addBuf.length);
      while (prefixLen < minLen && delBuf[prefixLen] === addBuf[prefixLen]) {
        prefixLen++;
      }
      if (prefixLen > 0) {
        const sharedPrefix = delBuf.slice(0, prefixLen);
        tokens.push({
          kind: "equal",
          id: `${pid}::eq-${eqIdx++}`,
          oldText: sharedPrefix,
          newText: sharedPrefix,
        });
        delBuf = delBuf.slice(prefixLen);
        addBuf = addBuf.slice(prefixLen);
      }

      let suffixLen = 0;
      const remMin = Math.min(delBuf.length, addBuf.length);
      while (
        suffixLen < remMin &&
        delBuf[delBuf.length - 1 - suffixLen] === addBuf[addBuf.length - 1 - suffixLen]
      ) {
        suffixLen++;
      }
      const sharedSuffix = suffixLen > 0 ? delBuf.slice(delBuf.length - suffixLen) : "";
      if (suffixLen > 0) {
        delBuf = delBuf.slice(0, delBuf.length - suffixLen);
        addBuf = addBuf.slice(0, addBuf.length - suffixLen);
      }

      if (delBuf || addBuf) {
        tokens.push({
          kind: "change",
          id: `${pid}::hunk-${hunkIdx++}`,
          oldText: delBuf,
          newText: addBuf,
        });
      }
      if (sharedSuffix) {
        tokens.push({
          kind: "equal",
          id: `${pid}::eq-${eqIdx++}`,
          oldText: sharedSuffix,
          newText: sharedSuffix,
        });
      }
    }
  }

  return tokens;
}

/**
 * Align two versions' paragraph lists by stable pid (matching novelstudio/versions.py).
 */
export function buildChapterDiff(baseParas: Paragraph[], targetParas: Paragraph[]): ParagraphDiffRow[] {
  const oldMap = new Map<string, Paragraph>();
  for (const p of baseParas) {
    oldMap.set(p.pid, p);
  }

  const seen = new Set<string>();
  const rows: ParagraphDiffRow[] = [];

  for (const p of targetParas) {
    seen.add(p.pid);
    const prev = oldMap.get(p.pid);
    if (!prev) {
      rows.push({
        pid: p.pid,
        scene: p.scene,
        op: "added",
        oldText: null,
        newText: p.text,
        tokens: [
          {
            kind: "change",
            id: `${p.pid}::hunk-0`,
            oldText: "",
            newText: p.text,
          },
        ],
      });
    } else if (prev.text !== p.text) {
      rows.push({
        pid: p.pid,
        scene: p.scene ?? prev.scene,
        op: "changed",
        oldText: prev.text,
        newText: p.text,
        tokens: computeInlineTokens(p.pid, prev.text, p.text),
      });
    } else {
      rows.push({
        pid: p.pid,
        scene: p.scene,
        op: "same",
        oldText: p.text,
        newText: p.text,
        tokens: [
          {
            kind: "equal",
            id: `${p.pid}::eq-0`,
            oldText: p.text,
            newText: p.text,
          },
        ],
      });
    }
  }

  for (const p of baseParas) {
    if (!seen.has(p.pid)) {
      rows.push({
        pid: p.pid,
        scene: p.scene,
        op: "removed",
        oldText: p.text,
        newText: null,
        tokens: [
          {
            kind: "change",
            id: `${p.pid}::hunk-0`,
            oldText: p.text,
            newText: "",
          },
        ],
      });
    }
  }

  return rows;
}

/**
 * Reconstruct the resolved paragraph list given per-hunk decisions ('accept' | 'reject' | undefined).
 * Unresolved hunks default to 'accept' when previewing target, or when applying resolved text we only
 * finalize decided hunks!
 */
export function resolveHunkInParagraphs(
  baseParas: Paragraph[],
  targetParas: Paragraph[],
  hunkId: string,
  decision: "accept" | "reject"
): { nextBase: Paragraph[]; nextTarget: Paragraph[] } {
  const rows = buildChapterDiff(baseParas, targetParas);
  const nextBase: Paragraph[] = [];
  const nextTarget: Paragraph[] = [];

  for (const row of rows) {
    const hasTargetHunk = row.tokens.some((t) => t.id === hunkId);
    if (!hasTargetHunk) {
      if (row.oldText !== null) {
        nextBase.push({ seq: nextBase.length, pid: row.pid, scene: row.scene, text: row.oldText });
      }
      if (row.newText !== null) {
        nextTarget.push({ seq: nextTarget.length, pid: row.pid, scene: row.scene, text: row.newText });
      }
      continue;
    }

    // Apply this single hunk decision so both base & target converge on this hunk (disappearing from pending diffs!)
    let mergedBase = "";
    let mergedTarget = "";
    for (const tok of row.tokens) {
      if (tok.kind === "equal") {
        mergedBase += tok.oldText;
        mergedTarget += tok.newText;
      } else if (tok.id === hunkId) {
        const chosen = decision === "accept" ? tok.newText : tok.oldText;
        mergedBase += chosen;
        mergedTarget += chosen;
      } else {
        mergedBase += tok.oldText;
        mergedTarget += tok.newText;
      }
    }

    if (mergedBase.trim()) {
      nextBase.push({ seq: nextBase.length, pid: row.pid, scene: row.scene, text: mergedBase });
    }
    if (mergedTarget.trim()) {
      nextTarget.push({ seq: nextTarget.length, pid: row.pid, scene: row.scene, text: mergedTarget });
    }
  }

  return { nextBase, nextTarget };
}
