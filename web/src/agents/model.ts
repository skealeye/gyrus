// Pure logic behind the agents list: durations, ordering across sessions, keeping rows stable between updates.
import type { AgentRow } from "../net/hubClient";

/** Rows shown before the list scrolls. */
export const MAX_VISIBLE = 8;

const pad = (n: number) => String(n).padStart(2, "0");

/** "44s", "5m 16s", "1h 02m". Negative or NaN counts as 0s. */
export function durationText(seconds: number): string {
  const s = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0;
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${pad(s % 60)}s`;
  return `${Math.floor(s / 3600)}h ${pad(Math.floor((s % 3600) / 60))}m`;
}

/** The same rows in the same order (compared by identity): then the previous array can be kept, so a list that treats a new array as new rows is not fed one each render. */
export function sameListed<T extends { sid: string; row: AgentRow }>(a: readonly T[], b: readonly T[]): boolean {
  return a.length === b.length && a.every((x, i) => x.sid === b[i].sid && x.row === b[i].row);
}

/** Every listed session's rows, oldest first; ties keep session order, then row order. Returns a new array. */
export function allRows(bySid: Record<string, AgentRow[]>, order: string[]): { sid: string; row: AgentRow }[] {
  const out: { sid: string; row: AgentRow }[] = [];
  for (const sid of order) for (const row of bySid[sid] ?? []) out.push({ sid, row });
  // Array.prototype.sort is stable, so equal `started` keeps the push order.
  return out.sort((a, b) => a.row.started - b.row.started);
}

/**
 * The next snapshot in the previous order: rows still present (with their fresh data) first, new rows appended
 * in their incoming order. `leaving` are previous rows that are gone, for the slide-out animation.
 */
export function merge(prev: AgentRow[], next: AgentRow[]): { rows: AgentRow[]; leaving: AgentRow[] } {
  const fresh = new Map(next.map((r) => [r.id, r]));
  const kept = prev.filter((r) => fresh.has(r.id)).map((r) => fresh.get(r.id)!);
  const known = new Set(prev.map((r) => r.id));
  return {
    rows: [...kept, ...next.filter((r) => !known.has(r.id))],
    leaving: prev.filter((r) => !fresh.has(r.id)),
  };
}

export function listTitle(name: string | null): string {
  return `Agents working · ${name ?? "every session"}`;
}

/** The chip bumps when its number changes; not on its first render, and not as it hides (down to 0). */
export function shouldBump(prev: number | null, next: number): boolean {
  return prev !== null && prev !== next && next > 0;
}

/** A folded tile chip's item in the header's ⋯ menu. */
export function menuLabel(count: number): string {
  return `Agents (${count})`;
}

/** A row as the open list shows it: `leaving` rows play their slide-out in place, then the list drops them. */
export type ShownRow = { row: AgentRow; leaving: boolean };

/**
 * The list's rows after an update: shown rows keep their place (fresh data, or marked leaving when gone; a leaving
 * row that is back comes back to life), and new rows are appended in their incoming order. Keys never change.
 */
export function listRows(prev: ShownRow[], next: AgentRow[]): ShownRow[] {
  const fresh = new Map(next.map((r) => [r.id, r]));
  const shown = new Set(prev.map((x) => x.row.id));
  const kept = prev.map((x) => {
    const r = fresh.get(x.row.id);
    return r ? { row: r, leaving: false } : { row: x.row, leaving: true };
  });
  return [...kept, ...next.filter((r) => !shown.has(r.id)).map((row) => ({ row, leaving: false }))];
}
