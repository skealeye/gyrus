// Pure logic behind the picker's conversations step: the confirm label, question search, paging and times.
import { findRanges, type Range } from "../catchup/model";
import type { ConversationRow } from "../net/hubClient";

export const PAGE = 20;

export type Action = "Start" | "Go to its tile" | "Bring into Gyrus" | "Resume";
export type Filtered = { row: ConversationRow; ranges: { first: Range[]; last: Range[] } };

/** What the confirm button says for the selected choice (null = + New conversation). */
export function actionLabel(row: ConversationRow | null): Action {
  if (!row) return "Start";
  if (row.tag === "open") return "Go to its tile";
  if (row.tag === "outside") return "Bring into Gyrus";
  return "Resume";
}

/** Rows with any question containing `q` (case-insensitive), with the matches in the first and last questions. */
export function filterRows(rows: ConversationRow[], q: string): Filtered[] {
  const n = q.trim();
  if (!n) return rows.map((row) => ({ row, ranges: { first: [], last: [] } }));
  const lower = n.toLowerCase();
  return rows
    .filter((r) => r.questions.some((t) => t.toLowerCase().includes(lower)) || [r.first, r.last].some((t) => t.toLowerCase().includes(lower)))
    .map((row) => ({ row, ranges: { first: findRanges(row.first, n), last: findRanges(row.last, n) } }));
}

/** Whether Enter in the search box may confirm: not while the search has text and nothing matches (no silent new start). */
export function enterConfirms(q: string, matchCount: number): boolean {
  return !q.trim() || matchCount > 0;
}

/** The first `shown` rows, and whether any are left for Show more. */
export function page<T>(rows: T[], shown: number): { rows: T[]; more: boolean } {
  return { rows: rows.slice(0, shown), more: rows.length > shown };
}

/** When a conversation was last active (Unix seconds), as the list says it; "" when unknown. */
export function whenText(now: number, at: number | null): string {
  if (!at) return "";
  const min = Math.max(0, now - at) / 60;
  if (min < 1) return "now";
  if (min < 60) return `${Math.floor(min)} min ago`;
  const h = min / 60;
  if (h < 24) return `${Math.floor(h)}h ago`;
  const d = Math.floor(h / 24);
  if (d < 2) return "yesterday";
  if (d < 7) return `${d} days ago`;
  if (d < 14) return "last week";
  if (d < 60) return `${Math.floor(d / 7)} weeks ago`;
  const m = Math.floor(d / 30);
  return m < 12 ? `${m} months ago` : `${Math.floor(d / 365)} ${d < 730 ? "year" : "years"} ago`;
}

/**
 * The tile already showing a conversation: by the row's session id, else by each tile's Claude conversation id.
 * undefined when no tile has it (its tile closed meanwhile).
 */
export function tileFor(sidByKey: Map<number, string>, sid: string | undefined, id: string, claudeIdOf: (sid: string) => string | undefined): number | undefined {
  let byId: number | undefined;
  for (const [key, s] of sidByKey) {
    if (sid && s === sid) return key;
    if (byId === undefined && claudeIdOf(s) === id) byId = key;
  }
  return byId;
}
