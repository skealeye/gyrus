import { useEffect, useRef, useState } from "react";
import { useSettings } from "../theme/SettingsContext";
import { NAME_MAX, folderKey, newSnippet, type Snippet, type SnippetMode } from "../snippets/model";
import {
  checkDraft, createUndoWindow, firstLine, isValid, lastPart, removeAt, reorderKeepingEdit, restoreAt, scopeLabel, upsert,
} from "../snippets/editor";
import type { Projects, ProjectsApi } from "../tiles/tileModel";
import { throttleTrailing } from "./overlayKeys";
import type { SettingEntry } from "./search";
import type { CardProps } from "./sections";

export const SNIPPETS_ENTRIES: SettingEntry[] = [
  { id: "snippets", section: "snippets", label: "Prompt snippets",
    help: "Saved prompts in each session's Snippets button. Send types the text and presses Enter; Insert types it and waits for you. Show in: every session or one project. Drag a row or press Alt+Up / Alt+Down to reorder." },
];

const TEXT_SAVE_MS = 250;
const projectsApi = () => (window as { pywebview?: { api?: ProjectsApi } }).pywebview?.api;
const dragId = { current: null as string | null };

/** Settings › Prompt snippets: the list, with an inline editor under the open row. */
export function SnippetsCard({ newSnippet: startNew }: CardProps) {
  const { settings, update } = useSettings();
  const list = settings.snippets;
  const listRef = useRef(list);
  listRef.current = list;
  const [projects, setProjects] = useState<Projects>({});
  const [openId, setOpenId] = useState<string | null>(null);
  const [draft, setDraft] = useState<Snippet | null>(null);
  const [deleted, setDeleted] = useState(false);
  const [overId, setOverId] = useState<string | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const rootRef = useRef<HTMLElement>(null);
  const refocus = useRef<string | null>(null);
  const focusName = useRef(false);

  const commit = (next: Snippet[], save: boolean) => {
    listRef.current = next;
    update({ snippets: next }, { save });
  };
  // Edits apply at once (so the tile menus follow); the write to disk is throttled, like the theme token editor.
  const [saver] = useState(() => throttleTrailing((s: Snippet) => {
    const next = upsert(listRef.current, s);
    listRef.current = next;
    update({ snippets: next });
  }, TEXT_SAVE_MS));
  const [undo] = useState(() => createUndoWindow(() => setDeleted(false)));
  useEffect(() => () => { saver.flush(); undo.dispose(); }, [saver, undo]);

  useEffect(() => {
    let live = true;
    projectsApi()?.projects?.().then((p) => { if (live && p) setProjects(p); }).catch(() => {});
    return () => { live = false; };
  }, []);

  const openNew = () => {
    saver.flush();
    const s = newSnippet();
    focusName.current = true;
    setDraft(s);
    setOpenId(s.id);
  };
  const started = useRef(false);
  useEffect(() => {
    if (startNew && !started.current) { started.current = true; openNew(); }
  }, [startNew]); // eslint-disable-line react-hooks/exhaustive-deps -- once, on open

  useEffect(() => { // after a reorder or a new row, put the focus where the user was working
    if (focusName.current && nameRef.current) { focusName.current = false; nameRef.current.focus(); }
    if (refocus.current) {
      rootRef.current?.querySelector<HTMLElement>(`[data-sn="${refocus.current}"] .sn-rowbtn`)?.focus();
      refocus.current = null;
    }
  });

  const toggle = (s: Snippet) => {
    saver.flush();
    if (openId === s.id) { setOpenId(null); setDraft(null); return; } // an unsaved invalid edit is dropped
    setOpenId(s.id);
    setDraft(s);
  };
  const edit = (patch: Partial<Snippet>, now = false) => {
    if (!draft) return;
    const next = { ...draft, ...patch };
    setDraft(next);
    if (!isValid(next)) return; // stays in the editor, not saved until valid
    commit(upsert(listRef.current, next), false);
    saver.push(next);
    if (now) saver.flush();
  };
  const move = (id: string, delta: number) => {
    saver.flush();
    if (!listRef.current.some((s) => s.id === id)) return;
    commit(reorderKeepingEdit(listRef.current, draft, id, delta), true);
    refocus.current = id;
  };
  const remove = (id: string) => {
    saver.flush();
    setOpenId(null);
    setDraft(null);
    const r = removeAt(listRef.current, id);
    if (!r) return; // a new snippet that was never saved: nothing to undo
    commit(r.list, true);
    undo.start(r.at);
    setDeleted(true);
  };
  const undelete = () => {
    const at = undo.undo();
    setDeleted(false);
    if (at) commit(restoreAt(listRef.current, at), true);
  };

  const rows = draft && !list.some((s) => s.id === draft.id) ? [draft, ...list] : list;
  const projectChoices = Object.values(projects).map((p) => ({ value: p.folder, label: p.name || lastPart(p.folder) }))
    .sort((a, b) => a.label.localeCompare(b.label));

  return (
    <section ref={rootRef} className="set-card" aria-labelledby="h-snippets" data-card="snippets">
      <div className="set-card-head">
        <h2 id="h-snippets">Prompt snippets</h2>
        <div className="set-actions">
          <button type="button" className="set-btn" onClick={openNew}>+ New snippet</button>
        </div>
      </div>
      <p className="set-help">Each session's Snippets button lists these. Drag a row, or focus it and press Alt+Up / Alt+Down, to reorder.</p>
      {deleted && (
        <p className="sn-deleted" role="status">Deleted · <button type="button" className="set-link" onClick={undelete}>Undo</button></p>
      )}
      {!rows.length && <p className="set-none">No snippets yet.</p>}
      <ul className="sn-list">
        {rows.map((s) => {
          const open = openId === s.id && draft !== null;
          const shown = open ? draft! : s;
          const errs = open ? checkDraft(draft!) : {};
          const saved = list.some((x) => x.id === s.id);
          return (
            <li key={s.id} className="sn-row" data-sn={s.id} data-open={open ? "" : undefined} data-over={overId === s.id ? "" : undefined}
              draggable={saved && !open}
              onDragStart={(e) => { dragId.current = s.id; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", s.id); }}
              onDragOver={(e) => { if (dragId.current && saved) { e.preventDefault(); setOverId(s.id); } }}
              onDragLeave={() => setOverId((cur) => (cur === s.id ? null : cur))}
              onDragEnd={() => { dragId.current = null; setOverId(null); }}
              onDrop={(e) => {
                e.preventDefault();
                const from = dragId.current;
                dragId.current = null;
                setOverId(null);
                const l = listRef.current;
                const a = l.findIndex((x) => x.id === from);
                const b = l.findIndex((x) => x.id === s.id);
                if (from && a >= 0 && b >= 0 && a !== b) move(from, b - a);
              }}>
              <button type="button" className="sn-rowbtn" aria-expanded={open}
                onClick={() => toggle(s)}
                onKeyDown={(e) => {
                  if (!e.altKey || (e.key !== "ArrowUp" && e.key !== "ArrowDown") || !saved) return;
                  e.preventDefault(); // not a page scroll
                  move(s.id, e.key === "ArrowUp" ? -1 : 1);
                }}>
                <span className="sn-rname">{shown.name.trim() || "Untitled"}</span>
                <span className="sn-rtext">{firstLine(shown.text)}</span>
                <span className="sn-rtag">{shown.mode === "send" ? "Send" : "Insert"}</span>
                <span className="sn-rscope">{scopeLabel(shown.project, projects)}</span>
              </button>
              {open && (
                <div className="sn-editor"
                  onKeyDown={(e) => { // Esc closes the editor, not the page
                    if (e.key !== "Escape" || (e.target as HTMLElement).tagName === "SELECT") return;
                    e.preventDefault();
                    saver.flush();
                    setOpenId(null);
                    setDraft(null);
                    refocus.current = s.id;
                  }}>
                  <div className="set-group">
                    <label className="set-field-label" htmlFor={`sn-name-${s.id}`}>Name</label>
                    <input ref={nameRef} id={`sn-name-${s.id}`} className="sn-input" maxLength={NAME_MAX} value={draft!.name}
                      aria-invalid={errs.name ? true : undefined}
                      onChange={(e) => edit({ name: e.currentTarget.value })} onBlur={() => saver.flush()} />
                    {errs.name && <p className="set-error" role="alert">{errs.name} Not saved yet.</p>}
                  </div>
                  <div className="set-group">
                    <label className="set-field-label" htmlFor={`sn-text-${s.id}`}>Text</label>
                    <textarea id={`sn-text-${s.id}`} className="sn-input sn-text" rows={4} value={draft!.text}
                      aria-invalid={errs.text ? true : undefined}
                      onChange={(e) => edit({ text: e.currentTarget.value })} onBlur={() => saver.flush()} />
                    {errs.text && <p className="set-error" role="alert">{errs.text} Not saved yet.</p>}
                  </div>
                  <div className="set-two">
                    <div className="set-group">
                      <label className="set-field-label" htmlFor={`sn-mode-${s.id}`}>When clicked</label>
                      <select id={`sn-mode-${s.id}`} className="set-select" value={draft!.mode}
                        onChange={(e) => edit({ mode: e.currentTarget.value as SnippetMode }, true)}>
                        <option value="send">Send (types it and presses Enter)</option>
                        <option value="insert">Insert (types it, you press Enter)</option>
                      </select>
                    </div>
                    <div className="set-group">
                      <label className="set-field-label" htmlFor={`sn-project-${s.id}`}>Show in</label>
                      <select id={`sn-project-${s.id}`} className="set-select"
                        value={projectChoices.find((c) => draft!.project !== null && folderKey(c.value) === folderKey(draft!.project!))?.value ?? draft!.project ?? ""}
                        onChange={(e) => edit({ project: e.currentTarget.value || null }, true)}>
                        <option value="">Every project (global)</option>
                        {draft!.project !== null && !projectChoices.some((c) => folderKey(c.value) === folderKey(draft!.project!)) && (
                          <option value={draft!.project}>{lastPart(draft!.project)}</option>
                        )}
                        {projectChoices.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
                      </select>
                    </div>
                  </div>
                  <div className="set-actions">
                    <button type="button" className="set-link set-link-danger" onClick={() => remove(s.id)}>Delete</button>
                  </div>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
