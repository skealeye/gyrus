// The update note and Settings > Updates talk to the desktop api through this; Python decides what is newer or dismissed.

export type UpdateInfo =
  | { status: "available"; version: string; dismissed: boolean }
  | { status: "off" | "skipped" | "current" | "silent" | "error" };

export type InstallResult = { ok: boolean; message?: string };

export type UpdateApi = {
  check_update?: (force: boolean) => Promise<UpdateInfo>;
  dismiss_update?: (version: string) => Promise<unknown>;
  install_update?: () => Promise<InstallResult>;
  update_supported?: () => Promise<boolean>;
};

export const updateApi = (): UpdateApi | undefined =>
  (window as { pywebview?: { api?: UpdateApi } }).pywebview?.api;

/** Runs `run` once the desktop api exists: at once if it is already there, else on pywebviewready (pywebview fills its
 *  api only after the page loads). Returns a cleanup that drops the wait. */
export function whenApiReady(get: () => UpdateApi | undefined, run: () => void, target: EventTarget = window): () => void {
  let stop = false;
  if (get()) { run(); return () => { stop = true; }; }
  const onReady = () => { if (!stop) run(); };
  target.addEventListener("pywebviewready", onReady, { once: true });
  return () => { stop = true; target.removeEventListener("pywebviewready", onReady); };
}

/** The version the note offers, or null: nothing newer, or the user said Later to this version. */
export function noteVersion(info: UpdateInfo | null, hiddenFor: string | null): string | null {
  if (!info || info.status !== "available" || info.dismissed || info.version === hiddenFor) return null;
  return info.version;
}

/** The result line under Check now. */
export function checkLine(info: UpdateInfo | null): string {
  if (!info) return "";
  if (info.status === "available") return `Gyrus ${info.version} is available`;
  if (info.status === "current") return "You're up to date";
  if (info.status === "error" || info.status === "silent") return "Couldn't check for updates";
  return "";
}

export const INSTALLING = "Downloading and checking…";
const NOT_STARTED = "The update didn't start";

/** Update (the note's and Settings' button): download, verify and hand over to the silent installer. Always settles. */
export async function installUpdate(get: () => UpdateApi | undefined): Promise<InstallResult> {
  try {
    const r = await get()?.install_update?.();
    return r ?? { ok: false, message: NOT_STARTED };
  } catch {
    return { ok: false, message: NOT_STARTED };
  }
}

export type UpdatesCardState = { phase: "idle" | "checking" | "installing"; info: UpdateInfo | null; result?: InstallResult };
export type UpdatesView = { line: string; button: string | null; checkDisabled: boolean; installDisabled: boolean };

/** Settings › Updates: the line under Check now and the Update to X button. A manual check offers the update even if
 *  the note was told Later. */
export function updatesView(s: UpdatesCardState): UpdatesView {
  const version = s.info?.status === "available" ? s.info.version : null;
  const button = s.phase === "checking" || !version ? null : `Update to ${version}`;
  const busy = s.phase !== "idle";
  let line = s.phase === "checking" ? "" : checkLine(s.info);
  if (s.phase === "installing") line = INSTALLING;
  else if (s.result?.ok && version) line = `Gyrus closes, installs ${version} and opens again`;
  else if (s.result && !s.result.ok) line = s.result.message || NOT_STARTED;
  return { line, button, checkDisabled: busy, installDisabled: busy };
}

// A manual check that finds an update tells the title-bar note, which otherwise checks only at startup.
const found = new Set<(info: UpdateInfo) => void>();
export function onUpdateFound(fn: (info: UpdateInfo) => void): () => void {
  found.add(fn);
  return () => { found.delete(fn); };
}
export function announceUpdate(info: UpdateInfo | null): void {
  if (info?.status === "available") for (const fn of [...found]) fn(info);
}

/** Holds what the note shows. check() asks Python (it applies the once-a-day rule); later() hides until a newer version. */
export function createNote(source: UpdateApi | undefined | (() => UpdateApi | undefined)) {
  const current = typeof source === "function" ? source : () => source; // a getter: the api can arrive after the note is made
  let info: UpdateInfo | null = null;
  let hiddenFor: string | null = null;
  return {
    async check(force = false): Promise<UpdateInfo | null> {
      try { info = (await current()?.check_update?.(force)) ?? null; } catch { info = null; }
      return info;
    },
    version: () => noteVersion(info, hiddenFor),
    /** A manual check found this: show it, even a version the user said Later to. */
    offer(next: UpdateInfo) {
      if (next.status !== "available") return;
      info = { ...next, dismissed: false };
      hiddenFor = null;
    },
    later() {
      const v = noteVersion(info, hiddenFor);
      if (v === null) return;
      hiddenFor = v;
      void current()?.dismiss_update?.(v)?.catch?.(() => {});
    },
  };
}
