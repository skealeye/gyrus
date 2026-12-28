import type { SessionStatus } from "../net/hubClient";
import { projectKey } from "./names";

export interface ProjectInfo { folder: string; name?: string; color?: string }
export type Projects = Record<string, ProjectInfo>;

/** The Task 1 desktop-api methods the tile menu uses (absent in a plain browser). */
export interface ProjectsApi {
  projects?: () => Promise<Projects>;
  set_project_name?: (folder: string, name: string | null) => Promise<Projects>;
  set_project_color?: (folder: string, color: string | null) => Promise<Projects>;
  open_folder?: (folder: string) => Promise<boolean>;
  /** A link clicked in a terminal: http(s) opens in Chrome; a path or file:// URL (relative paths against cwd) opens
   * ("open": a file in its default app, a folder in Explorer) or shows in its folder in Explorer ("reveal"). */
  open_link?: (target: string, cwd: string | null, action?: "open" | "reveal") => Promise<boolean>;
  /** What a clicked terminal link is, for its menu, and the file or folder it resolves to. */
  link_info?: (target: string, cwd: string | null) => Promise<import("../ui/terminalLinks").LinkInfo>;
}

export const PROJECT_COLORS = ["#4dabf7", "#69db7c", "#ffa94d", "#da77f2", "#ff8787", "#3bc9db"];
export const SWATCHES = [...PROJECT_COLORS, "#ffd43b", "#9aa1ad"];
export const PULSE_SECONDS = 120;

function normalize(folder: string): string {
  return folder.replace(/[\\/]+/g, "/").replace(/\/+$/, "").toLowerCase();
}

export function projectColor(folder: string): string {
  let h = 0;
  for (const ch of normalize(folder)) h = (Math.imul(h, 31) + ch.charCodeAt(0)) >>> 0;
  return PROJECT_COLORS[h % PROJECT_COLORS.length];
}

/** The saved colour for this folder, else the stable auto colour. */
export function tileColor(folder: string, projects: Projects): string {
  return projects[projectKey(folder)]?.color ?? projectColor(folder);
}

export function tileName(folder: string, existing: string[], customBase?: string): string {
  const parts = folder.split(/[\\/]+/).filter(Boolean);
  const base = customBase || (parts.at(-1) ?? (folder || "Session"));
  if (!existing.includes(base)) return base;
  for (let n = 2; ; n++) {
    const name = `${base} · ${n}`;
    if (!existing.includes(name)) return name;
  }
}

function duration(seconds: number, fine: boolean): string {
  const s = Math.max(0, Math.floor(seconds));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 10 && fine) return `${m}m ${s % 60}s`;
  if (m < 60) return `${m}m`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

export function pillLabel(s: SessionStatus, now: number): string {
  if (s.ended) return "Session ended";
  const d = now - s.since;
  switch (s.state) {
    case "starting": return "Starting…";
    case "working": return `Working · ${duration(d, true)}`;
    case "your_turn": return `Your turn · ${duration(d, false)}`;
    case "permission": return "Needs permission";
    case "idle": return `Idle · ${duration(d, false)}`;
  }
}

/** `pulseFor`: seconds the pulse runs (Settings > Alerts; Infinity = until answered). */
export function alertLevel(s: SessionStatus, now: number, pulseFor: number = PULSE_SECONDS): "none" | "pulse" | "glow" {
  if (s.ended || (s.state !== "your_turn" && s.state !== "permission")) return "none";
  return now - s.since < pulseFor ? "pulse" : "glow";
}

export const STATE_COLOR: Record<SessionStatus["state"], string> = {
  starting: "var(--muted)", working: "var(--accent)", your_turn: "var(--warn)", permission: "var(--err)", idle: "var(--muted)",
};

/** Closing a session that is mid-turn (working, or blocked on a permission) asks for confirmation first. */
export function needsStopConfirm(s: SessionStatus | null): boolean {
  return !!s && !s.ended && (s.state === "working" || s.state === "permission");
}
