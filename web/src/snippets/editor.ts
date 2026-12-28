import { NAME_MAX, folderKey, moveSnippet, type Snippet } from "./model";
import type { Projects } from "../tiles/tileModel";

/** How long "Deleted · Undo" stays up; after this the delete is final. */
export const UNDO_MS = 5000;

/** What is wrong with an edit (empty = fine). A bad edit stays in the editor and is not saved. */
export function checkDraft(s: Snippet): { name?: string; text?: string } {
  const out: { name?: string; text?: string } = {};
  const name = s.name.trim();
  if (!name) out.name = "A name is required.";
  else if (name.length > NAME_MAX) out.name = `Keep the name to ${NAME_MAX} characters or fewer.`;
  if (!s.text.trim()) out.text = "The text can't be empty.";
  return out;
}

export const isValid = (s: Snippet): boolean => Object.keys(checkDraft(s)).length === 0;

/** Replaces the snippet with the same id in place (name trimmed), or adds it on top when it is new. */
export function upsert(list: Snippet[], s: Snippet): Snippet[] {
  const clean = { ...s, name: s.name.trim() };
  const i = list.findIndex((x) => x.id === s.id);
  if (i < 0) return [clean, ...list];
  const out = list.slice();
  out[i] = clean;
  return out;
}

/** Moves a snippet; an edit still waiting to be written is applied first so the move can't lose it. */
export function reorderKeepingEdit(list: Snippet[], pending: Snippet | null, id: string, delta: number): Snippet[] {
  const base = pending && isValid(pending) && list.some((s) => s.id === pending.id) ? upsert(list, pending) : list;
  return moveSnippet(base, id, delta);
}

export type Removed = { snippet: Snippet; index: number };

export function removeAt(list: Snippet[], id: string): { list: Snippet[]; at: Removed } | null {
  const index = list.findIndex((s) => s.id === id);
  if (index < 0) return null;
  return { list: list.filter((s) => s.id !== id), at: { snippet: list[index], index } };
}

/** Puts a deleted snippet back at its old index (clamped to the list). */
export function restoreAt(list: Snippet[], at: Removed): Snippet[] {
  const out = list.slice();
  out.splice(Math.min(at.index, out.length), 0, at.snippet);
  return out;
}

/** The undo window: one pending delete at a time. A new delete makes the previous one final. dispose() = page closed. */
export function createUndoWindow(onExpire: () => void, ms = UNDO_MS) {
  let timer: ReturnType<typeof setTimeout> | null = null;
  let held: Removed | null = null;
  const stop = () => { if (timer) clearTimeout(timer); timer = null; };
  return {
    start(at: Removed) {
      stop();
      held = at;
      timer = setTimeout(() => { timer = null; held = null; onExpire(); }, ms);
    },
    undo(): Removed | null {
      const at = held;
      held = null;
      stop();
      return at;
    },
    dispose() { held = null; stop(); },
  };
}

export const lastPart = (p: string): string => p.split(/[\\/]+/).filter(Boolean).at(-1) ?? p;

/** Global, the project's display name, or (folder not in the project list) its last path part. */
export function scopeLabel(folder: string | null, projects: Projects): string {
  if (folder === null) return "Global";
  const key = folderKey(folder);
  const hit = Object.values(projects).find((p) => folderKey(p.folder) === key);
  return hit?.name || lastPart(folder);
}

export const firstLine = (text: string): string => text.split(/\r?\n/).find((l) => l.trim()) ?? "";
