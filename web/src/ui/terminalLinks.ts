import type { ProjectsApi } from "../tiles/tileModel";
import { showToast } from "./toastStore";

/** What a clicked link is (desktop_api.link_info): an http(s) URL, an existing file or folder, or nothing it can open. */
export type LinkKind = "url" | "file" | "folder" | "missing";
export interface LinkInfo { kind: LinkKind; path: string | null }

export type LinkAction = "open" | "reveal" | "copy-link" | "copy-path";
export interface LinkMenuEntry { id: LinkAction; icon: string; label: string; disabled?: boolean }

/** The link menu's items: Open, then Go to folder (Explorer, selected in its folder) for a path or Copy link for a URL. */
export function linkMenuItems(kind: LinkKind): LinkMenuEntry[] {
  switch (kind) {
    case "url":
      return [{ id: "open", icon: "🌐", label: "Open" }, { id: "copy-link", icon: "⧉", label: "Copy link" }];
    case "file":
      return [{ id: "open", icon: "📄", label: "Open" }, { id: "reveal", icon: "📂", label: "Go to folder" },
        { id: "copy-path", icon: "⧉", label: "Copy path" }];
    case "folder":
      return [{ id: "open", icon: "📂", label: "Open" }, { id: "reveal", icon: "↰", label: "Go to folder" },
        { id: "copy-path", icon: "⧉", label: "Copy path" }];
    default:
      return [{ id: "open", icon: "⚠", label: "Not found", disabled: true }];
  }
}

/** An http(s) URL needs no question to the desktop app; anything else is a path (or a scheme it refuses). */
export function isWebLink(target: string): boolean {
  return /^https?:\/\//i.test(target.trim());
}

const desktopApi = () => (window as { pywebview?: { api?: ProjectsApi } }).pywebview?.api;

/** What a clicked link is; null when there's no desktop app to ask. */
export async function terminalLinkInfo(target: string, cwd: string | null): Promise<LinkInfo | null> {
  if (isWebLink(target)) return { kind: "url", path: null };
  const api = desktopApi();
  if (!api?.link_info) return null;
  try {
    return await api.link_info(target, cwd);
  } catch {
    return { kind: "missing", path: null };
  }
}

/** Carry out a link menu item; a toast says so when it can't. */
export function runLinkAction(action: LinkAction, target: string, cwd: string | null, info: LinkInfo): void {
  if (action === "copy-link" || action === "copy-path") {
    const text = action === "copy-path" ? (info.path ?? target) : target;
    const copied = navigator.clipboard?.writeText(text);
    if (!copied) return showToast("Couldn't copy that");
    copied.then(() => showToast(action === "copy-path" ? "Path copied" : "Link copied"), () => showToast("Couldn't copy that"));
    return;
  }
  const api = desktopApi();
  if (!api?.open_link) return showToast("Opening links needs the desktop app");
  const failed = () => showToast("Couldn't open that link");
  api.open_link(target, cwd, action).then((ok) => { if (!ok) failed(); }, failed);
}

/** A link found in one line of terminal text: `start` and `end` are 0-based string offsets, end exclusive. */
export interface FoundLink { text: string; start: number; end: number }

// A URL, or a drive-letter path (C:\... or C:/...), running up to whitespace, a quote, a bracket or a pipe.
// Paths with spaces in them aren't found whole: a space ends the link.
const LINK_RE = /\bhttps?:\/\/[^\s"'`<>()[\]{}|]+|(?<![A-Za-z0-9])[A-Za-z]:[\\/][^\s"'`<>()[\]{}|*?]*/gi;
// Sentence punctuation that follows a link rather than belonging to it.
const TRAILING_RE = /[.,;:!?'")\]]+$/;

/** One terminal cell: its characters ("" when empty) and width (0 for the second half of a wide character). */
export interface Cell { chars: string; width: number }
/** A link placed on the terminal row: 1-based columns, `endX` inclusive (xterm's IBufferRange convention). */
export interface CellLink { text: string; startX: number; endX: number }

/** The links in one terminal row, placed on its cells (wide characters before a link don't shift it). */
export function findCellLinks(cells: Cell[]): CellLink[] {
  let text = "";
  const cellOf: number[] = []; // the cell each UTF-16 unit of `text` came from
  cells.forEach((c, x) => {
    if (c.width === 0) return;
    const chars = c.chars || " ";
    text += chars;
    for (let i = 0; i < chars.length; i++) cellOf.push(x);
  });
  return findLinks(text).map((l) => {
    const last = cellOf[l.end - 1];
    return { text: l.text, startX: cellOf[l.start] + 1, endX: last + (cells[last].width || 1) };
  });
}

/** The http(s) URLs and Windows absolute paths in a line, with trailing punctuation trimmed (a :line or :line:col suffix is kept). */
export function findLinks(line: string): FoundLink[] {
  const out: FoundLink[] = [];
  for (const m of line.matchAll(LINK_RE)) {
    const text = m[0].replace(TRAILING_RE, ""); // digits stay, so a :12 or :12:5 suffix survives
    if (/^https?:\/\/$/i.test(text)) continue; // a bare scheme is no link
    out.push({ text, start: m.index, end: m.index + text.length });
  }
  return out;
}
