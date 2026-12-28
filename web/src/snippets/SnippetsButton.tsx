import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { dropdownKey, type DropState } from "../ui/dropdownKeys";
import type { SessionStatus } from "../net/hubClient";
import { useSettings } from "../theme/SettingsContext";
import { canSend, snippetsFor } from "./model";
import { screenShowsChoice } from "./screen";
import { sendSnippet, type SendGuard } from "./send";
import "../ui/Dropdown.css";
import "./snippets.css";

export const BLOCKED_NOTE = "Snippets can't answer Claude's question";
const FLASH_MS = 1200;

export type SettingsJump = { initial: string; newSnippet?: boolean };

interface Props {
  folder: string | null;
  status: SessionStatus | null;
  live: boolean;
  placement?: "up" | "down";
  write: (data: string) => boolean;
  visibleLines: () => string[]; // the terminal's live screen, read at click time and again before Enter
  onDone: () => void; // hand the keyboard back to the terminal
  onOpenSettings: (jump: SettingsJump) => void;
}

/** The Snippets button of a tile's control row: a list of saved prompts, in the Dropdown's look. A click sends (or
 *  inserts) one after re-checking the session's latest status and the screen (a permission prompt, a question or the
 *  folder-trust dialog drawn before the status says so), and Send re-checks both before its Enter, so a prompt is
 *  never answered by accident. */
export function SnippetsButton({ folder, status, live, placement = "up", write, visibleLines, onDone, onOpenSettings }: Props) {
  const { settings } = useSettings();
  const id = useId();
  const [state, setState] = useState<DropState>({ open: false, active: 0 });
  const [flash, setFlash] = useState<"sent" | "blocked" | null>(null);
  const [screenBlocked, setScreenBlocked] = useState(false); // the screen showed a choice when the list opened or on a click
  const statusRef = useRef(status);
  statusRef.current = status;
  const liveRef = useRef(live);
  liveRef.current = live;
  const linesRef = useRef(visibleLines);
  linesRef.current = visibleLines;
  const guard = useRef<SendGuard>({ status: statusRef, live: liveRef, screen: () => linesRef.current() }).current;
  const menuRef = useRef<HTMLDivElement>(null);
  const flashTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cancelSend = useRef<() => void>(() => {});
  useEffect(() => () => {
    if (flashTimer.current) clearTimeout(flashTimer.current);
    cancelSend.current(); // a pending Enter must not fire into a tile that is gone
  }, []);

  const rows = snippetsFor(settings.snippets, folder);
  const allowed = canSend(status, live) && !screenBlocked;
  const shownRows = allowed ? rows : [];
  const count = shownRows.length + 2; // the rows, then "+ New snippet" and "Edit snippets…"

  // Keep the open menu inside the tile (it clips), like the Dropdown.
  useLayoutEffect(() => {
    const m = menuRef.current;
    if (!state.open || !m) return;
    const clip = m.closest(".tile") ?? document.documentElement;
    const c = clip.getBoundingClientRect();
    const PAD = 4;
    m.style.left = "";
    m.style.maxWidth = `${Math.max(0, c.width - 2 * PAD)}px`;
    const r = m.getBoundingClientRect();
    const shift = Math.min(Math.max(0, r.right - (c.right - PAD)), Math.max(0, r.left - (c.left + PAD)));
    if (shift > 0) m.style.left = `${-shift}px`;
    const list = m.querySelector("ul");
    if (list) {
      list.style.maxHeight = "";
      const room = placement === "up" ? r.bottom - (c.top + PAD) : c.bottom - PAD - r.top;
      const over = r.height - room;
      if (over > 0) list.style.maxHeight = `${Math.max(60, list.getBoundingClientRect().height - over)}px`;
    }
  }, [state.open, placement, rows.length]);

  const close = () => { setState((s) => ({ ...s, open: false })); setScreenBlocked(false); };
  const open = () => {
    setScreenBlocked(screenShowsChoice(linesRef.current()));
    setState({ open: true, active: 0 });
  };
  const showFlash = (f: "sent" | "blocked") => {
    setFlash(f);
    if (flashTimer.current) clearTimeout(flashTimer.current);
    flashTimer.current = setTimeout(() => setFlash(null), FLASH_MS);
  };
  const choose = (i: number) => {
    if (i < shownRows.length) {
      cancelSend.current();
      const r = sendSnippet(shownRows[i], guard, write, showFlash);
      if (r.result === "blocked") {
        // Keep the list open with the note in place of the rows.
        setScreenBlocked(true);
        setState({ open: true, active: 0 });
        return;
      }
      cancelSend.current = r.cancel;
      close();
      onDone();
    } else {
      close();
      onOpenSettings(i === shownRows.length ? { initial: "snippets", newSnippet: true } : { initial: "snippets" });
    }
  };
  const tip = !live ? undefined : allowed ? "Send a saved prompt to this session" : BLOCKED_NOTE;

  return (
    <div className="dd sn" data-placement={placement}>
      <button type="button" className="dd-btn sn-btn" aria-haspopup="listbox" aria-expanded={state.open} aria-controls={`${id}-list`}
        aria-activedescendant={state.open ? `${id}-${state.active}` : undefined} disabled={!live} aria-disabled={live && !allowed ? true : undefined}
        data-blocked={live && !allowed ? "" : undefined} data-sent={flash === "sent" ? "" : undefined} data-refused={flash === "blocked" ? "" : undefined} title={tip}
        onClick={() => (state.open ? close() : open())}
        onBlur={close}
        onKeyDown={(e) => {
          const r = dropdownKey(state, e.key, count, -1);
          if (r.handled) { e.preventDefault(); e.stopPropagation(); }
          if (e.key === "Escape" && state.open) onDone();
          if (r.choose !== undefined) choose(r.choose);
          else if (r.state.open && !state.open) open();
          else setState(r.state);
        }}>
        {flash === "sent" ? <span className="sn-sent" role="status">Sent</span>
          : flash === "blocked" ? <span className="sn-sent" role="status">{BLOCKED_NOTE}</span>
          : <span className="dd-value">Snippets</span>}
        <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </button>
      {state.open && (
        <div ref={menuRef} className="dd-menu sn-menu">
          <ul id={`${id}-list`} role="listbox" aria-label="Snippets">
            {!allowed && <li role="presentation" className="sn-note" onMouseDown={(e) => e.preventDefault()}>{BLOCKED_NOTE}</li>}
            {allowed && rows.length === 0 && <li role="presentation" className="sn-note" onMouseDown={(e) => e.preventDefault()}>No snippets yet.</li>}
            {shownRows.map((s, i) => (
              <li key={s.id} id={`${id}-${i}`} role="option" aria-selected={false} data-active={i === state.active ? "" : undefined}
                title={s.text} onMouseDown={(e) => e.preventDefault()} onMouseEnter={() => setState({ open: true, active: i })} onClick={() => choose(i)}>
                <span className="sn-name">{s.name}</span>
                <span className="sn-tag">{s.mode === "insert" ? "Insert" : "Send"}{s.project ? " · project" : ""}</span>
              </li>
            ))}
            {["+ New snippet", "Edit snippets…"].map((label, k) => {
              const i = shownRows.length + k;
              return (
                <li key={label} id={`${id}-${i}`} role="option" aria-selected={false} className="sn-action" data-first={k === 0 ? "" : undefined}
                  data-active={i === state.active ? "" : undefined} onMouseDown={(e) => e.preventDefault()}
                  onMouseEnter={() => setState({ open: true, active: i })} onClick={() => choose(i)}>{label}</li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
