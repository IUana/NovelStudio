import {
  Delta,
  Entity,
  Fact,
  Thread,
  ThreadEvent,
  ThreadRuntimeStatus,
} from "@/types/studio";

/**
 * Pure TypeScript mirror of novelstudio/canon.py:
 * Replays live deltas up to `uptoCh` to compute exact temporal state (`state_after(ch)`)
 * and thread progression (`thread_status(ch)`).
 */
export function entityLabel(entities: Entity[], idOrName: string): string {
  const found = entities.find((e) => e.id === idOrName);
  return found ? found.name : idOrName;
}

export function describeFact(
  entities: Entity[],
  f: {
    entity: string;
    slot: string;
    key: string;
    value: string;
    from_ch: number;
    days?: number | null;
  }
): string {
  const entName = entityLabel(entities, f.entity);
  const keyLabel = f.key ? entityLabel(entities, f.key) : "";
  const slotTxt = f.key ? `${f.slot}[${keyLabel}]` : f.slot;
  const valTxt = f.slot === "位置" ? entityLabel(entities, f.value) : f.value;
  let desc = `${entName} · ${slotTxt} = ${valTxt}（第${f.from_ch}章起`;
  if (f.days) {
    desc += `，预计持续 ${f.days} 天`;
  }
  return desc + "）";
}

export function replayFactsFromDeltas(entities: Entity[], deltas: Delta[]): Fact[] {
  const sourceRank = (src: string) => (src === "bible" ? 0 : src === "extract" ? 1 : 2);
  const sorted = [...deltas]
    .filter((d) => !d.void)
    .sort((a, b) => a.ch - b.ch || sourceRank(a.source) - sourceRank(b.source) || a.id - b.id);

  const openMap = new Map<string, Fact>();
  const allFacts: Fact[] = [];

  for (const d of sorted) {
    const slotKey = `${d.entity}::${d.slot}::${d.key || ""}`;
    const prev = openMap.get(slotKey);
    if (prev) {
      prev.to_ch = d.ch;
      prev.end_delta = d.id;
      openMap.delete(slotKey);
    }
    if (d.op === "set" && d.value !== null && d.value !== undefined) {
      const fact: Fact = {
        id: d.id,
        entity: d.entity,
        slot: d.slot,
        key: d.key || "",
        value: d.value,
        days: d.days ?? null,
        from_ch: d.ch,
        to_ch: null,
        end_delta: null,
        text: describeFact(entities, {
          entity: d.entity,
          slot: d.slot,
          key: d.key || "",
          value: d.value,
          from_ch: d.ch,
          days: d.days,
        }),
        quote: d.quote ?? null,
        pid: d.pid ?? null,
        source_ch: d.ch,
        source: d.source,
      };
      allFacts.push(fact);
      openMap.set(slotKey, fact);
    }
  }

  return allFacts;
}

/**
 * 章号 → 故事顺序（seq）。Live 模式下后端给每章一个 seq（D36）：前传写在后面、章号更大，故事上却更早，
 * 所以「第 N 章时的状态」只能比 seq，不能比章号。离线演示没有 seq 表，退回章号（单部时两者同序）。
 * 设定集等 ch ≤ 0 的 seq 就是 ch 本身，和后端 hierarchy.story_seq 一致。
 */
export type SeqMap = Record<string, number>;

export function seqOf(ch: number, seqMap?: SeqMap): number {
  if (ch <= 0 || !seqMap) return ch;
  return seqMap[String(ch)] ?? ch;
}

/** 半开区间 [from, to) 是否包含第 ch 章结束时：和后端作者视角的 state_after 是同一条规则 */
export function isFactActiveAt(f: Fact, ch: number, seqMap?: SeqMap): boolean {
  if (seqMap && f.from_seq !== undefined) {
    const cur = seqOf(ch, seqMap);
    return f.from_seq <= cur && (f.to_seq === null || f.to_seq === undefined || f.to_seq > cur);
  }
  return f.from_ch <= ch && (f.to_ch === null || f.to_ch > ch);
}

export function getStateAfter(facts: Fact[], ch: number, entityId?: string, seqMap?: SeqMap): Fact[] {
  return facts.filter((f) => isFactActiveAt(f, ch, seqMap) && (!entityId || f.entity === entityId));
}

/** 第 ch 章开写前（故事顺序上紧挨它之前）生效的事实：from < seq(ch) ≤ to。不用 ch - 1，那可能是别的部 */
export function getStateBefore(facts: Fact[], ch: number, entityId?: string, seqMap?: SeqMap): Fact[] {
  const cur = seqOf(ch, seqMap);
  return facts.filter((f) => {
    if (entityId && f.entity !== entityId) return false;
    const useSeq = !!seqMap && f.from_seq !== undefined;
    const from = useSeq ? f.from_seq! : f.from_ch;
    const to = useSeq ? f.to_seq ?? null : f.to_ch;
    return from < cur && (to === null || to >= cur);
  });
}

export function getThreadStatuses(
  threads: Thread[],
  events: ThreadEvent[],
  uptoCh: number,
  seqMap?: SeqMap
): ThreadRuntimeStatus[] {
  const upto = seqOf(uptoCh, seqMap);
  const map = new Map<string, ThreadRuntimeStatus>();
  for (const t of threads) {
    map.set(t.id, {
      ...t,
      planted: null,
      resolved: null,
      advanced: [],
    });
  }

  for (const ev of events) {
    if (seqOf(ev.ch, seqMap) > upto) continue;   // 事件本身已按故事顺序排好（Live 下后端排的）
    const item = map.get(ev.thread);
    if (!item) continue;
    if (ev.kind === "resolve") {
      if (item.planted === null) item.planted = ev.ch;
      item.resolved = ev.ch;
    } else if (item.planted === null) {
      item.planted = ev.ch;
    } else if (ev.kind === "advance" || ev.ch !== item.planted) {
      if (!item.advanced.includes(ev.ch)) {
        item.advanced.push(ev.ch);
      }
    }
  }

  return Array.from(map.values());
}
