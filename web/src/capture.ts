/**
 * Screen capture bridge. Python (desktop_api.py) does the capturing and calls back into the page:
 * window.__gyrusCaptured(sid, path) types the saved file's path into that session's terminal,
 * window.__gyrusCaptureError(sid, msg) shows msg, window.__gyrusRecording(sid | null) says which session is recording.
 */
import { insertPaths } from "./fileDrop";
import { showToast } from "./ui/toastStore";

interface CaptureApi {
  capture_screenshot?: (sid: string) => Promise<unknown>;
  start_recording?: (sid: string) => Promise<unknown>;
  stop_recording?: () => Promise<unknown>;
  cancel_recording?: (sid: string) => Promise<unknown>;
  capture_status?: () => Promise<{ ffmpeg?: boolean; recording?: string | null }>;
}

const api = (): CaptureApi | undefined => (typeof window === "undefined" ? undefined : (window as { pywebview?: { api?: CaptureApi } }).pywebview?.api);

let recording: string | null = null;
const starting = new Set<string>(); // sessions whose start (the area pick, ffmpeg launch) hasn't been answered yet
let listeners: Array<(sid: string | null) => void> = [];

function setRecording(sid: string | null): void {
  if (sid === recording) return;
  recording = sid;
  for (const l of listeners) l(sid);
}

export const recordingSid = (): string | null => recording;

export function subscribeRecording(l: (sid: string | null) => void): () => void {
  listeners.push(l);
  return () => { listeners = listeners.filter((x) => x !== l); };
}

const swallow = (p: Promise<unknown> | undefined) => { p?.catch(() => {}); };

export function takeScreenshot(sid: string): void {
  swallow(api()?.capture_screenshot?.(sid));
}

/** Stops the recording when `sid` is the one recording, otherwise starts one; the outcome comes back through the window callbacks. */
export function toggleRecording(sid: string): void {
  const a = api();
  if (recording === sid) swallow(a?.stop_recording?.());
  else if (!starting.has(sid)) {  // a second click while the area is being picked must not start again
    starting.add(sid);
    swallow(a?.start_recording?.(sid));
  }
}

/** A session closed: a recording of it is discarded (nothing is typed). */
export function onSessionGone(sid: string): void {
  starting.delete(sid);
  swallow(api()?.cancel_recording?.(sid));  // also covers a session that ends during the area pick
}

let ffmpeg: Promise<boolean> | null = null;

/** Whether recording is possible (ffmpeg found). Asked once per app load (once the desktop API exists); the same call seeds the recording state after a page reload. */
export function ffmpegAvailable(): Promise<boolean> {
  const a = api();
  if (!a) return Promise.resolve(false); // the desktop API isn't injected yet: not an answer, so not cached
  ffmpeg ??= (async () => {
    try {
      const s = await a.capture_status?.();
      if (!s) return false;
      if (typeof s.recording === "string") setRecording(s.recording);
      return s.ffmpeg === true;
    } catch {
      return false;
    }
  })();
  return ffmpeg;
}

declare global {
  interface Window {
    __gyrusCaptured?: (sid: string, path: string) => void;
    __gyrusCaptureError?: (sid: string, msg: string) => void;
    __gyrusRecording?: (sid: string | null) => void;
  }
}
if (typeof window !== "undefined") {
  window.__gyrusCaptured = (sid, path) => {
    if (!insertPaths(sid, [path])) showToast("Capture saved: " + path);
  };
  window.__gyrusCaptureError = (sid, msg) => { starting.delete(sid); showToast(msg); };
  window.__gyrusRecording = (sid) => {
    if (typeof sid === "string") starting.delete(sid);
    else starting.clear();  // null: a pick was cancelled or a recording ended; only one start runs at a time
    setRecording(typeof sid === "string" ? sid : null);
  };
}
