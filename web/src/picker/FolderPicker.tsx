import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ConversationRow } from "../net/hubClient";
import { projectColor } from "../tiles/tileModel";
import { Conversations } from "./Conversations";
import { breadcrumbs, filterDirs, folderName, moveSelection, pathFromInput, redirectToFilter } from "./pickerModel";
import type { Dir, KeyTarget } from "./pickerModel";
import "./FolderPicker.css";

interface Listing { path: string | null; parent: string | null; dirs: Dir[]; error: string | null; }

export interface PickerApi {
  list_dir?: (path: string | null) => Promise<Listing>;
  recent_folders?: () => Promise<string[]>;
  start_folder?: () => Promise<string>;
  pick_folder?: () => Promise<string | null>;
}

interface Props {
  api: PickerApi | undefined;
  /** + New conversation in the chosen folder. */
  onPick: (folder: string) => void;
  onClose: () => void;
  /** The folder's earlier conversations (absent without a hub: only + New conversation). */
  conversations?: (cwd: string) => Promise<ConversationRow[]>;
  onResume: (folder: string, id: string) => void;
  onGoTo: (sid: string | undefined, folder: string, id: string) => void;
}

/** New session: pick a folder, then start fresh there or pick up one of its earlier conversations. */
export function FolderPicker({ api, onPick, onClose, conversations, onResume, onGoTo }: Props) {
  const [chosen, setChosen] = useState<string | null>(null); // the folder whose conversations show
  const [listing, setListing] = useState<Listing>({ path: null, parent: null, dirs: [], error: null });
  const [recents, setRecents] = useState<string[]>([]);
  const [filter, setFilter] = useState("");
  const [sel, setSel] = useState(-1);
  const [failed, setFailed] = useState(false); // the last navigation could not open its folder
  const [loaded, setLoaded] = useState(false);
  const [loading, setLoading] = useState(false);
  const reqId = useRef(0);
  const nativeBusy = useRef(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const visible = useMemo(() => filterDirs(listing.dirs, filter), [listing.dirs, filter]);
  const selected = sel >= 0 && sel < visible.length ? visible[sel] : null;

  const navigate = useCallback(async (path: string | null, selectName?: string): Promise<boolean> => {
    const id = ++reqId.current;
    setLoading(true);
    try {
      const r = await api!.list_dir!(path);
      if (id !== reqId.current) return false;
      if (r.error && path !== null) {
        setFailed(true); // stay on the current path
        return false;
      }
      setFailed(false);
      setListing(r);
      setFilter("");
      const at = selectName ? r.dirs.findIndex((d) => d.name.toLowerCase() === selectName.toLowerCase()) : -1;
      setSel(at);
      return true;
    } catch {
      if (id === reqId.current) setFailed(true);
      return false;
    } finally {
      if (id === reqId.current) setLoading(false);
    }
  }, [api]);

  useEffect(() => {
    if (!api?.list_dir) {
      setLoaded(true);
      return;
    }
    let live = true;
    void (async () => {
      const [rec, start] = await Promise.all([
        api.recent_folders?.().catch(() => [] as string[]) ?? [],
        api.start_folder?.().catch(() => null) ?? null,
      ]);
      if (!live) return;
      setRecents(rec.slice(0, 10));
      // An unreadable start folder falls back to the drives list rather than an empty view.
      if (!(await navigate(start ?? null)) && start != null && live) await navigate(null);
      if (live) setLoaded(true);
    })();
    return () => { live = false; };
  }, [api, navigate]);

  // Changing the filter selects the first match so Enter works straight after typing.
  useEffect(() => { setSel(filter.trim() && visible.length ? 0 : -1); }, [filter]);

  useEffect(() => {
    listRef.current?.querySelector<HTMLElement>('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [sel]);

  const openHere = useCallback(() => {
    const target = selected?.path ?? listing.path;
    if (target) setChosen(target);
  }, [selected, listing.path]);

  const goUp = useCallback(() => {
    if (listing.path === null) return;
    void navigate(listing.parent, folderName(listing.path));
  }, [listing, navigate]);

  const browseNative = useCallback(async () => {
    if (nativeBusy.current || !api?.pick_folder) return;
    nativeBusy.current = true;
    try {
      const folder = await api.pick_folder();
      if (folder) setChosen(folder);
    } finally {
      nativeBusy.current = false;
    }
  }, [api]);

  // Window capture phase: the picker owns the keyboard while open, so nothing reaches the terminal behind it.
  const handlers = useRef({ openHere, goUp, navigate, selected, visible, sel, filter, onClose, chosen });
  handlers.current = { openHere, goUp, navigate, selected, visible, sel, filter, onClose, chosen };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const h = handlers.current;
      if (h.chosen !== null) return; // the conversations step has the keyboard
      const onButton = (e.target as HTMLElement | null)?.tagName === "BUTTON";
      const swallow = () => { e.preventDefault(); e.stopPropagation(); };
      if (e.key === "Escape") { swallow(); h.onClose(); return; }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        swallow();
        setSel(moveSelection(h.sel, h.visible.length, e.key === "ArrowDown" ? "down" : "up"));
      } else if (e.key === "Enter" && e.ctrlKey) {
        swallow();
        h.openHere();
      } else if (e.key === "Enter" && !onButton) {
        swallow();
        const typed = pathFromInput(h.filter);
        if (typed) void h.navigate(typed);
        else if (h.selected) void h.navigate(h.selected.path);
      } else if (e.key === "Backspace" && h.filter === "") {
        swallow();
        h.goUp();
      } else if (e.key === "Tab") {
        return; // native tab order inside the dialog
      } else if (!(e.target instanceof HTMLInputElement)) {
        // Focus slipped out of the filter box: keep stray typing away from the terminal underneath.
        e.stopPropagation();
        const el = e.target as HTMLElement | null;
        const kind: KeyTarget = el?.tagName === "BUTTON" ? "button" : el?.getAttribute?.("role") === "option" ? "row" : "other";
        if (redirectToFilter(e.key, e.ctrlKey, e.metaKey, kind)) inputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  const crumbs = breadcrumbs(listing.path);
  const unavailable = loaded && !api?.list_dir;
  return (
    <div className="picker-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="picker-card" role="dialog" aria-modal="true" aria-label="New session">
        <h2 className="picker-title">New session</h2>

        {chosen !== null ? (
          <Conversations folder={chosen} load={conversations} onBack={() => setChosen(null)} onClose={onClose}
            onStart={onPick} onResume={onResume} onGoTo={onGoTo} />
        ) : (<>
          {recents.length > 0 && (
            <section className="picker-section">
              <div className="picker-label">Recent</div>
              <div className="picker-recents">
                {recents.map((p) => (
                  <button key={p} className="picker-row" onClick={() => setChosen(p)} title={p}>
                    <span className="picker-dot" style={{ background: projectColor(p) }} />
                    <span className="picker-name">{folderName(p)}</span>
                    <span className="picker-path">{p}</span>
                  </button>
                ))}
              </div>
            </section>
          )}

          <section className="picker-section picker-browse">
            <div className="picker-label">Browse</div>
            <nav className="picker-crumbs" aria-label="Current folder">
              {crumbs.map((c, i) => (
                <span key={`${i}-${c.label}`} className="picker-crumb-wrap">
                  {i > 0 && <span className="picker-sep">›</span>}
                  <button className="picker-crumb" data-current={i === crumbs.length - 1 ? "" : undefined}
                    onClick={() => void navigate(c.path)}>{c.label}</button>
                </span>
              ))}
            </nav>
            <input ref={inputRef} className="picker-filter" autoFocus placeholder="Filter folders, or paste a path…" value={filter}
              onChange={(e) => setFilter(e.target.value)} aria-label="Filter folders" />
            <div className="picker-list" ref={listRef} role="listbox" aria-label="Folders">
              {unavailable && <div className="picker-error">Folder browsing is unavailable outside the Gyrus window</div>}
              {loading && <div className="picker-loading" role="status"><span className="picker-spinner" />Loading…</div>}
              {failed && <div className="picker-error" role="alert">Can't open this folder</div>}
              {visible.map((d, i) => (
                <div key={d.path} className="picker-row" role="option" aria-selected={i === sel}
                  data-selected={i === sel ? "" : undefined} onClick={() => setSel(i)}
                  onDoubleClick={() => void navigate(d.path)}>
                  <span className="picker-dot" style={{ background: projectColor(d.path) }} />
                  <span className="picker-name">{d.name}</span>
                </div>
              ))}
              {loaded && !loading && !unavailable && !failed && visible.length === 0 && (
                <div className="picker-empty">{pathFromInput(filter) ? "Press Enter to open that folder" : filter ? "No matching folders" : "No subfolders"}</div>
              )}
            </div>
          </section>

          <footer className="picker-footer">
            <button className="picker-link" onClick={() => void browseNative()}>Browse with Windows…</button>
            <span className="picker-spacer" />
            <button className="btn" onClick={onClose}>Cancel</button>
            <button className="btn btn-primary" disabled={!selected && !listing.path} onClick={openHere}>
              {selected ? `Open ${selected.name}` : "Open here"} <kbd>Ctrl+Enter</kbd>
            </button>
          </footer>
        </>)}
      </div>
    </div>
  );
}
