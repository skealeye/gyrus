// Pure logic behind the Catch up overlay: ordering, "asking", filter matching, NEW, grid movement.
import type { Exchange, OutsideRow, SessionStatus, Summary } from "../net/hubClient";

export type { Summary };

/** [start, end) offsets into the shown text. */
export type Range = [number, number];
export type Ranges = { name: Range[]; question: Range[]; answer: Range[] };
export type Match = {
  hit: boolean;
  /** The exchange to show on the card; undefined when the session has no exchanges. */
  shown?: { question: string; answer: string };
  /** The shown exchange is an older one that matched the filter. */
  earlier: boolean;
  ranges: Ranges;
};

/** 0 needs you, 1 working, 2 idle (or unknown), 3 ended (after every live session). */
function group(status: SessionStatus | undefined): number {
  if (status?.ended) return 3;
  switch (status?.state) {
    case "your_turn":
    case "permission":
      return 0;
    case "working":
    case "starting":
      return 1;
    default:
      return 2;
  }
}

/** Needs-you, working, idle, then ended; newest activity first within each group. Returns a new array. */
export function order(items: Summary[], statusOf: (sid: string) => SessionStatus | undefined): Summary[] {
  return items
    .map((s, i) => ({ s, i, g: group(statusOf(s.sid)) }))
    .sort((a, b) => a.g - b.g || b.s.activity - a.s.activity || a.i - b.i)
    .map((x) => x.s);
}

/** Claude is asking the user something: a permission prompt, or the answer's last paragraph ends with "?". */
export function asking(summary: Summary, status: SessionStatus | undefined): boolean {
  if (status && !status.ended && status.state === "permission") return true;
  const paragraphs = (summary.answer ?? "").trim().split(/\n\s*\n/);
  // Trailing markdown/closing punctuation (**bold?**, (right?), `x?`) doesn't hide the question mark.
  return paragraphs[paragraphs.length - 1].replace(/[\s*_`"')\]]+$/, "").endsWith("?");
}

/** Every case-insensitive occurrence of `needle` in `text`. */
export function findRanges(text: string, needle: string): Range[] {
  const out: Range[] = [];
  if (!needle) return out;
  const hay = text.toLowerCase();
  const n = needle.toLowerCase();
  for (let i = hay.indexOf(n); i >= 0; i = hay.indexOf(n, i + n.length)) out.push([i, i + n.length]);
  return out;
}

/**
 * Case-insensitive substring filter over the name and the exchanges.
 * A name match or a latest-exchange match shows the latest exchange. Otherwise the newest older
 * exchange that matches is shown, with earlier: true. The older answer shown is the full answer when the
 * filter matches in it (so the ranges point at visible text), else its last text block.
 * An empty filter is a hit that shows the latest exchange with no ranges.
 */
export function matchCard(filter: string, name: string, summary: Summary, history?: Exchange[]): Match {
  const latest = summary.question === null ? undefined : { question: summary.question, answer: summary.answer ?? "" };
  const none: Ranges = { name: [], question: [], answer: [] };
  if (!filter) return { hit: true, shown: latest, earlier: false, ranges: none };

  const ranges: Ranges = {
    name: findRanges(name, filter),
    question: latest ? findRanges(latest.question, filter) : [],
    answer: latest ? findRanges(latest.answer, filter) : [],
  };
  if (ranges.name.length || ranges.question.length || ranges.answer.length) {
    return { hit: true, shown: latest, earlier: false, ranges };
  }
  // The tail is the latest exchange only if it is the summary's question. Otherwise the history was
  // fetched before a newer summary arrived, and the tail is an older exchange (searched below).
  const tail = history?.[history.length - 1];
  const tailIsLatest = !!tail && tail.question === summary.question;
  // The latest exchange's full text can match where its last block (the summary's answer) doesn't.
  if (tail && tailIsLatest && (findRanges(tail.question, filter).length || findRanges(tail.answer, filter).length)) {
    return { hit: true, shown: latest, earlier: false, ranges };
  }
  for (let i = (history?.length ?? 0) - (tailIsLatest ? 2 : 1); i >= 0; i--) {
    const e = history![i];
    const q = findRanges(e.question, filter);
    const a = findRanges(e.answer, filter);
    if (!q.length && !a.length) continue;
    return {
      hit: true,
      shown: { question: e.question, answer: a.length ? e.answer : e.last || e.answer },
      earlier: true,
      ranges: { name: [], question: q, answer: a },
    };
  }
  return { hit: false, earlier: false, ranges: none };
}

/**
 * The filter over a conversation running outside Gyrus: its project name, folder, question and answer.
 * Only the name, question and answer are highlighted (the folder shows as plain text).
 */
export function matchOutside(filter: string, row: OutsideRow, name: string): Match {
  const shown = row.question === null ? undefined : { question: row.question, answer: row.answer ?? "" };
  if (!filter) return { hit: true, shown, earlier: false, ranges: { name: [], question: [], answer: [] } };
  const ranges: Ranges = {
    name: findRanges(name, filter),
    question: shown ? findRanges(shown.question, filter) : [],
    answer: shown ? findRanges(shown.answer, filter) : [],
  };
  const hit = !!(ranges.name.length || ranges.question.length || ranges.answer.length || findRanges(row.cwd, filter).length);
  return { hit, shown, earlier: false, ranges };
}

/** Activity newer than the time the user last looked (both Unix seconds). Never looked counts as 0. */
export function isNew(summary: Summary, lookedAt: number | undefined): boolean {
  return summary.activity > (lookedAt ?? 0);
}

/** Arrow-key selection in a grid of `cols` columns (cols 1 for the list). Clamps; other keys leave it alone. */
export function moveSel(sel: number, key: string, count: number, cols: number): number {
  if (count <= 0) return 0;
  sel = Math.max(0, Math.min(count - 1, sel));
  const step = ({ ArrowDown: cols, ArrowUp: -cols, ArrowLeft: -1, ArrowRight: 1 } as Record<string, number>)[key];
  if (step === undefined) return sel;
  return Math.max(0, Math.min(count - 1, sel + step));
}

/** What to look for in the terminal for a question: its first non-blank line, trimmed, at most 120 characters. */
export function searchTextFor(question: string): string {
  const first = question.split(/\r?\n/).find((l) => l.trim()) ?? "";
  return first.trim().slice(0, 120).trim();
}
