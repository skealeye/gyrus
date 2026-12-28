/**
 * Dropping files onto a terminal types their paths, as the normal claude CLI does.
 *
 * The page only sees a File (no path). The Python side (pywebview's DOM drop event) learns the real paths and
 * calls window.__gyrusDropped(paths); until then the drop waits here. If no paths come (image data dragged in
 * from a browser, say) the file's bytes are saved to a temp file by the desktop API and that path is typed instead.
 *
 * Python listens on an empty hidden sink element (gyrus/desktop_api.py watch_drops), not the document: pywebview
 * serializes the whole event it forwards, and a real drop's target/currentTarget would take the entire DOM with
 * it. forwardDrop re-dispatches just the files to the sink.
 */
const WAIT_MS = 400; // only if Python never answers (no pywebview, or the forward failed)
export const SINK_ID = "gyrus-drop-sink";

type Insert = (text: string) => void;
type Saver = (name: string, b64: string) => Promise<string | null>;

let pending: { insert: Insert; files: File[]; save: Saver | undefined; timer: ReturnType<typeof setTimeout> } | null = null;

export const hasFiles = (e: DragEvent): boolean => Array.from(e.dataTransfer?.types ?? []).includes("Files");

/** Paths as typed after a drop: quoted when they hold a space, one trailing space so more can follow. */
export function quotePaths(paths: string[]): string {
  return paths.map((p) => (/\s/.test(p) ? `"${p}"` : p)).join(" ") + " ";
}

const inserters = new Map<string, Insert>();

/** A terminal registers how text is typed into its session; the returned function unregisters it. */
export function registerInsert(sid: string, insert: Insert): () => void {
  inserters.set(sid, insert);
  return () => { if (inserters.get(sid) === insert) inserters.delete(sid); };
}

/** Types quoted paths into a session's terminal; false when no terminal is registered for it. */
export function insertPaths(sid: string, paths: string[]): boolean {
  const insert = inserters.get(sid);
  if (!insert) return false;
  insert(quotePaths(paths));
  return true;
}

async function toBase64(file: File): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

/** No real paths: keep the files' bytes in temp files (desktop API) and type those paths. */
async function saveAll(files: File[], insert: Insert, save: Saver | undefined): Promise<void> {
  if (!save) return;
  const paths: string[] = [];
  for (const f of files) {
    try {
      const p = await save(f.name, await toBase64(f));
      if (p) paths.push(p);
    } catch { /* an unreadable file is skipped */ }
  }
  if (paths.length) insert(quotePaths(paths));
}

/** A drop landed on a terminal: type its paths through `insert` once the Python side reports them (or save the bytes). */
export function startDrop(files: File[], insert: Insert, save: Saver | undefined): void {
  if (pending) clearTimeout(pending.timer);
  const timer = setTimeout(() => {
    pending = null;
    void saveAll(files, insert, save);
  }, WAIT_MS);
  pending = { insert, files, save, timer };
}

/** Hands the dropped files to Python's listener on the sink (a cheap event to serialize); false if there is none. */
export function forwardDrop(files: File[]): boolean {
  const sink = document.getElementById(SINK_ID);
  if (!sink || typeof DataTransfer === "undefined" || !files.length) return false;
  try {
    const dt = new DataTransfer();
    for (const f of files) dt.items.add(f); // the same File objects: WebView2 still knows their paths
    sink.dispatchEvent(new DragEvent("drop", { dataTransfer: dt }));
    return true;
  } catch {
    return false;
  }
}

/** Called from Python with the dropped files' real paths; an empty list means none had one (save the bytes now). */
export function deliverPaths(paths: unknown): void {
  if (!pending || !Array.isArray(paths)) return;
  const list = paths.filter((p): p is string => typeof p === "string" && p !== "");
  const { insert, files, save, timer } = pending;
  clearTimeout(timer);
  pending = null;
  if (list.length) insert(quotePaths(list));
  else void saveAll(files, insert, save);
}

declare global {
  interface Window { __gyrusDropped?: (paths: unknown) => void }
}
if (typeof window !== "undefined") window.__gyrusDropped = deliverPaths;
