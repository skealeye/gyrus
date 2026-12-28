import { composeSend } from "../tiles/compose";
import type { SessionStatus } from "../net/hubClient";
import type { Settings } from "../theme/settings";

export type SnippetMode = "send" | "insert";
export type Snippet = { id: string; name: string; text: string; mode: SnippetMode; project: string | null };

export const NAME_MAX = 40;

/** A folder path as a comparison key: slashes normalized, no trailing slash, case-insensitive (Windows). */
export const folderKey = (p: string): string => p.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();

/** The project's snippets first (stored order), then the global ones. A null folder gets only the global ones. */
export function snippetsFor(all: Snippet[], folder: string | null): Snippet[] {
  const key = folder === null ? null : folderKey(folder);
  const mine = key === null ? [] : all.filter((s) => s.project !== null && folderKey(s.project) === key);
  return [...mine, ...all.filter((s) => s.project === null)];
}

/** What to write to the pty: Send submits (via composeSend), Insert pastes without Enter. */
export function snippetPayload(s: Snippet): { body: string; submit: "\r" | null } {
  const c = composeSend(s.text);
  if (!c) return { body: "", submit: null };
  return { body: c.body, submit: s.mode === "send" ? c.submit : null };
}

/** Sending is off when the session is not live, is waiting on a permission prompt, or is still starting (the
 *  folder-trust dialog can be up). The screen check (screen.ts) covers the prompts the status doesn't report. */
export function canSend(status: SessionStatus | null, live: boolean): boolean {
  return live && status?.state !== "permission" && status?.state !== "starting";
}

export const SEED_SNIPPET: Snippet = {
  id: "seed-check-and-commit", name: "Run tests", mode: "send", project: null,
  text: "Run the tests and fix failures",
};

/** The one-time first-run patch (adds the starter snippet if absent), or null once done. */
export function seedPatch(settings: Pick<Settings, "snippets" | "snippetsSeeded">): Partial<Settings> | null {
  if (settings.snippetsSeeded) return null;
  const has = settings.snippets.some((s) => s.id === SEED_SNIPPET.id);
  return { snippets: has ? settings.snippets : [SEED_SNIPPET, ...settings.snippets], snippetsSeeded: true };
}

let counter = 0;
export function newSnippet(): Snippet {
  const id = typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `s${Date.now().toString(36)}${(counter++).toString(36)}${Math.random().toString(36).slice(2, 8)}`;
  return { id, name: "", text: "", mode: "send", project: null };
}

/** Moves a snippet by delta places, clamped to the list ends; unknown id returns the list unchanged. */
export function moveSnippet(list: Snippet[], id: string, delta: number): Snippet[] {
  const i = list.findIndex((s) => s.id === id);
  if (i < 0) return list;
  const j = Math.max(0, Math.min(list.length - 1, i + delta));
  if (j === i) return list;
  const out = list.slice();
  out.splice(j, 0, out.splice(i, 1)[0]);
  return out;
}

/** Validates stored snippets: bad entries and repeated ids are dropped, the rest keep their order. */
export function readSnippets(raw: unknown): Snippet[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: Snippet[] = [];
  for (const x of raw) {
    if (!x || typeof x !== "object") continue;
    const r = x as Record<string, unknown>;
    if (typeof r.id !== "string" || !r.id || seen.has(r.id)) continue;
    if (typeof r.name !== "string" || typeof r.text !== "string" || !r.text.trim()) continue;
    const name = r.name.trim();
    if (!name || name.length > NAME_MAX) continue;
    if (r.mode !== "send" && r.mode !== "insert") continue;
    if (r.project !== null && typeof r.project !== "string") continue;
    seen.add(r.id);
    out.push({ id: r.id, name, text: r.text, mode: r.mode, project: r.project || null });
  }
  return out;
}
