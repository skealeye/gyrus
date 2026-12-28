import { useEffect, useMemo, useRef, useState } from "react";
import { useSettings } from "../theme/SettingsContext";
import { overlayEscape } from "./overlayKeys";
import { matchSettings, visibleSections } from "./search";
import { ALL_ENTRIES, CARDS, SECTIONS } from "./sections";
import "./settings.css";

type Props = {
  onClose: () => void;
  /** Open at a card's action (e.g. "theme-rename"): that card is scrolled into view and told. */
  focus?: string;
  /** Open scrolled to this section id (e.g. "snippets"). */
  initial?: string;
  /** Open with a new snippet started (consumed by the snippets card). */
  newSnippet?: boolean;
};

/**
 * The Settings page: covers the window (sessions keep running underneath). Esc or the back button closes it; Esc
 * while a theme is previewed restores the theme first. Everything applies at once; there is no Save.
 */
export function SettingsPage({ onClose, focus, initial, newSnippet }: Props) {
  const { preview, previewing, sessionOnly } = useSettings();
  const [query, setQuery] = useState("");
  const [current, setCurrent] = useState(SECTIONS.some((s) => s.id === initial) ? initial! : SECTIONS[0].id);
  const rootRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const mainRef = useRef<HTMLElement>(null);
  const now = useRef({ previewing, onClose });
  now.current = { previewing, onClose };

  useEffect(() => {
    // On the window, so Esc still works after the focused element was removed (a name prompt closing, Delete).
    const onKey = (e: KeyboardEvent) => {
      const a = overlayEscape(e, now.current.previewing);
      if (a === "none") return;
      e.preventDefault();
      e.stopPropagation();
      if (a === "restore") preview(null);
      else now.current.onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [preview]);
  useEffect(() => { if (!focus && !initial) searchRef.current?.focus(); }, []); // eslint-disable-line react-hooks/exhaustive-deps -- on open only; a card opened at an action focuses its own control

  const visible = useMemo(() => new Set(matchSettings(query, ALL_ENTRIES)), [query]);
  const sections = useMemo(() => {
    const ids = visibleSections(query, SECTIONS.map((s) => s.id), ALL_ENTRIES);
    return SECTIONS.filter((s) => ids.includes(s.id));
  }, [query]);
  const searching = !!query.trim();

  // The nav follows the scroll: the last section whose top has reached the top of the pane.
  const onScroll = () => {
    const main = mainRef.current;
    if (!main) return;
    let at = sections[0]?.id;
    for (const s of sections) {
      const el = main.querySelector<HTMLElement>(`[data-section="${s.id}"]`);
      if (el && el.offsetTop - main.offsetTop - main.scrollTop <= 24) at = s.id;
    }
    if (at && at !== currentShown) setCurrent(at);
  };
  const currentShown = sections.some((s) => s.id === current) ? current : sections[0]?.id; // a search hid the current one
  useEffect(() => {
    if (!focus) return;
    const card = CARDS.find((c) => focus.startsWith(c.id));
    if (card) mainRef.current?.querySelector(`[data-card="${card.id}"]`)?.scrollIntoView({ block: "start" });
  }, [focus]);

  useEffect(() => { // opened at a section: scroll to it once, on open
    if (initial) mainRef.current?.querySelector(`[data-section="${initial}"]`)?.scrollIntoView({ block: "start" });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const goTo = (id: string) => {
    setCurrent(id);
    mainRef.current?.querySelector(`[data-section="${id}"]`)?.scrollIntoView({ block: "start" });
  };

  return (
    <div ref={rootRef} className="set-page" role="dialog" aria-modal="true" aria-label="Settings" tabIndex={-1}>
      <header className="set-head">
        <button type="button" className="set-back" aria-label="Back to sessions" title="Back to sessions (Esc)" onClick={onClose}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M15 6l-6 6 6 6" /></svg>
        </button>
        <svg className="set-logo" width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
          <rect className="set-logo-on" x="1" y="1" width="7" height="7" rx="2" />
          <rect x="10" y="1" width="7" height="7" rx="2" /><rect x="1" y="10" width="7" height="7" rx="2" /><rect x="10" y="10" width="7" height="7" rx="2" />
        </svg>
        <span className="set-title">Settings</span>
        {sessionOnly && <span className="set-session-only" title="settings.json couldn't be read, so it isn't written over">Changes last until Gyrus closes</span>}
        <span className="set-sp" />
        <label className="set-search">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" /></svg>
          <input ref={searchRef} aria-label="Search settings" placeholder="Search settings" value={query}
            onChange={(e) => setQuery(e.currentTarget.value)}
            onKeyDown={(e) => { if (e.key === "Escape" && query) { e.preventDefault(); setQuery(""); } }} />
        </label>
      </header>

      <div className="set-body">
        <nav className="set-nav" aria-label="Settings sections">
          {sections.map((s) => (
            <a key={s.id} href={`#${s.id}`} aria-current={s.id === currentShown ? "page" : undefined}
              onClick={(e) => { e.preventDefault(); goTo(s.id); }}>{s.title}</a>
          ))}
        </nav>
        <main ref={mainRef} className="set-main" onScroll={onScroll}>
          {!sections.length && <p className="set-none">No settings match “{query.trim()}”.</p>}
          {sections.map((s) => {
            const cards = CARDS.filter((c) => c.section === s.id && (!searching || c.entries.some((x) => visible.has(x.id))));
            const columns = [0, 1].map((col) => cards.filter((c) => c.column === col)).filter((cs) => cs.length);
            return (
              <section key={s.id} id={s.id} data-section={s.id} className="set-section" aria-labelledby={`set-h-${s.id}`}>
                <h1 id={`set-h-${s.id}`}>{s.title}</h1>
                {!cards.length && <p className="set-none">Nothing to set here yet.</p>}
                <div className="set-cols">
                  {columns.map((cs, i) => (
                    <div key={i} className="set-col">
                      {cs.map((c) => <c.Card key={c.id} visible={new Set(c.entries.filter((x) => visible.has(x.id)).map((x) => x.id))}
                        focus={focus?.startsWith(c.id) ? focus : undefined} newSnippet={c.id === "snippets" ? newSnippet : undefined} />)}
                    </div>
                  ))}
                </div>
              </section>
            );
          })}
        </main>
      </div>
    </div>
  );
}
