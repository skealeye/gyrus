import { useEffect, useMemo, useRef, useState } from "react";
import { segments } from "../catchup/cards";
import type { Range } from "../catchup/model";
import type { ConversationRow } from "../net/hubClient";
import { projectColor } from "../tiles/tileModel";
import { actionLabel, enterConfirms, filterRows, page, PAGE, whenText } from "./conversationsModel";
import { moveSelection, redirectToFilter } from "./pickerModel";
import type { KeyTarget } from "./pickerModel";

/** A slow hub never leaves the list spinning: past this, only "+ New conversation" shows. */
const LOAD_MS = 10_000;

export interface ConversationsProps {
  folder: string;
  /** The folder's earlier conversations, newest first; absent without a hub. */
  load?: (cwd: string) => Promise<ConversationRow[]>;
  onBack: () => void;
  onClose: () => void;
  onStart: (folder: string) => void;
  /** Resume or Bring into Gyrus: a new tile resuming the conversation. */
  onResume: (folder: string, id: string) => void;
  /** Go to its tile: the conversation is open in Gyrus already (`sid` when the hub knows the session). */
  onGoTo: (sid: string | undefined, folder: string, id: string) => void;
}

function Marked({ text, ranges }: { text: string; ranges: Range[] }) {
  return <>{segments(text, ranges).map((s, i) => (s.m ? <mark key={i}>{s.t}</mark> : <span key={i}>{s.t}</span>))}</>;
}

function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const t = setTimeout(() => reject(new Error("timed out")), ms);
    p.then((v) => { clearTimeout(t); resolve(v); }, (e) => { clearTimeout(t); reject(e); });
  });
}

/** The picker's second step: start fresh in the chosen folder, or pick up one of its earlier conversations. */
export function Conversations({ folder, load, onBack, onClose, onStart, onResume, onGoTo }: ConversationsProps) {
  const [rows, setRows] = useState<ConversationRow[] | null>(load ? null : []); // null while loading
  const [q, setQ] = useState("");
  const [shown, setShown] = useState(PAGE);
  const [sel, setSel] = useState(0); // 0 = + New conversation, i + 1 = the i-th shown row
  const rootRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const [now, setNow] = useState(() => Date.now() / 1000); // the "2h ago" clock, read as the rows arrive

  // Loaded once per folder: a new `load` function from a parent re-render must not restart (and re-time) the request.
  const loadRef = useRef(load);
  loadRef.current = load;
  useEffect(() => {
    const load = loadRef.current;
    if (!load) return;
    let live = true;
    withTimeout(load(folder), LOAD_MS).then(
      (r) => { if (live) { setNow(Date.now() / 1000); setRows(r); } },
      () => { if (live) setRows([]); }, // the hub failed or is slow: only + New conversation
    );
    return () => { live = false; };
  }, [folder]);

  useEffect(() => { rootRef.current?.focus(); }, []);

  const matches = useMemo(() => filterRows(rows ?? [], q), [rows, q]);
  const paged = page(matches, shown);
  const chosen = sel > 0 ? paged.rows[sel - 1]?.row ?? null : null;
  const action = actionLabel(chosen);

  // A new search selects its first match, so Enter works straight after typing.
  useEffect(() => { setSel(q.trim() && matches.length ? 1 : 0); setShown(PAGE); }, [q]);

  useEffect(() => {
    listRef.current?.querySelector<HTMLElement>('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [sel]);

  const confirm = (row: ConversationRow | null) => {
    if (!row) onStart(folder);
    else if (row.tag === "open") onGoTo(row.sid, folder, row.id); // never a second copy of an open conversation
    else onResume(folder, row.id);
  };

  // Window capture phase, like the folder step: the picker owns the keyboard while open.
  const canEnter = enterConfirms(q, matches.length);
  const h = useRef({ confirm, chosen, count: paged.rows.length + 1, sel, q, canEnter, onBack, onClose });
  h.current = { confirm, chosen, count: paged.rows.length + 1, sel, q, canEnter, onBack, onClose };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const c = h.current;
      const onButton = (e.target as HTMLElement | null)?.tagName === "BUTTON";
      const swallow = () => { e.preventDefault(); e.stopPropagation(); };
      if (e.key === "Escape") { swallow(); c.onClose(); return; }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        swallow();
        setSel(moveSelection(c.sel, c.count, e.key === "ArrowDown" ? "down" : "up"));
      } else if (e.key === "Enter" && (e.ctrlKey || !onButton)) {
        swallow();
        if (c.canEnter) c.confirm(c.chosen);
      } else if (e.key === "Backspace" && c.q === "") {
        swallow();
        c.onBack();
      } else if (e.key === "Tab") {
        return;
      } else if (!(e.target instanceof HTMLInputElement)) {
        e.stopPropagation();
        const el = e.target as HTMLElement | null;
        const kind: KeyTarget = el?.tagName === "BUTTON" ? "button" : el?.getAttribute?.("role") === "option" ? "row" : "other";
        if (redirectToFilter(e.key, e.ctrlKey, e.metaKey, kind)) searchRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  const tag = (r: ConversationRow) => r.tag === "open" ? <span className="picker-tag picker-tag-open">OPEN</span>
    : r.tag === "outside" ? <span className="picker-tag picker-tag-outside">RUNNING OUTSIDE</span> : null;

  return (
    <div className="picker-convs-step" ref={rootRef} tabIndex={-1}>
      <div className="picker-folder">
        <span className="picker-dot" style={{ background: projectColor(folder) }} />
        <span className="picker-folder-path" title={folder}>{folder}</span>
        <button className="btn" onClick={onBack}>Change folder</button>
      </div>

      <div className="picker-list picker-convs" ref={listRef} role="listbox" aria-label="Conversations">
        <div className="picker-conv picker-conv-new" role="option" aria-selected={sel === 0} data-selected={sel === 0 ? "" : undefined}
          onClick={() => setSel(0)} onDoubleClick={() => confirm(null)}>
          <span className="picker-conv-first">+ New conversation</span>
        </div>
        {rows === null && <div className="picker-loading" role="status"><span className="picker-spinner" />Loading conversations…</div>}
        {!!rows?.length && (
          <>
            <div className="picker-convs-head">
              <span className="picker-label">Earlier conversations in this folder</span>
              <span className="picker-spacer" />
              <input ref={searchRef} className="picker-filter picker-search" placeholder="Search questions" value={q}
                onChange={(e) => setQ(e.target.value)} aria-label="Search questions" />
            </div>
            {paged.rows.map(({ row: r, ranges }, i) => (
              <div key={r.id} className="picker-conv" role="option" aria-selected={sel === i + 1} data-selected={sel === i + 1 ? "" : undefined}
                onClick={() => setSel(i + 1)} onDoubleClick={() => confirm(r)}>
                <span className="picker-conv-first"><Marked text={r.first} ranges={ranges.first} />{tag(r)}</span>
                <span className="picker-conv-meta">{whenText(now, r.at ?? r.mtime)}</span>
                <span className="picker-conv-last">Last: <Marked text={r.last} ranges={ranges.last} /></span>
                <span className="picker-conv-meta">{r.count} {r.count === 1 ? "question" : "questions"}</span>
              </div>
            ))}
            {!matches.length && <div className="picker-empty">No conversation matches</div>}
            {paged.more && <button className="picker-more" onClick={() => setShown((n) => n + PAGE)}>Show more</button>}
          </>
        )}
      </div>

      <footer className="picker-footer">
        {chosen?.tag === "outside" && <span className="picker-remind">Close the old window after it opens here.</span>}
        <span className="picker-spacer" />
        <button className="btn" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" onClick={() => confirm(chosen)}>{action} <kbd>Enter</kbd></button>
      </footer>
    </div>
  );
}
