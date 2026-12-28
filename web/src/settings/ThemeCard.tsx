import { useEffect, useRef, useState } from "react";
import { useSettings } from "../theme/SettingsContext";
import { resolveTheme } from "../theme/settings";
import { TOKEN_NAMES, type Theme, type TokenName } from "../theme/themes";
import { throttleTrailing } from "./overlayKeys";
import type { SettingEntry } from "./search";
import type { CardProps } from "./sections";
import { allThemes, ThemeGrid, useThemePreview } from "./ThemeGrid";
import { deleteTheme, duplicateTheme, parseThemeFile, renameTheme, setToken, themeFile, themeFileName } from "./themeModel";

export const THEME_ENTRIES: SettingEntry[] = [
  { id: "theme", section: "appearance", label: "Theme",
    help: "Click a theme to apply it across the whole app. Built-in themes are read-only; Duplicate and edit saves a copy under a new name." },
  { id: "theme-edit", section: "appearance", label: "Duplicate and edit", help: "Copy a theme, rename it and change its colors. Delete a custom theme." },
  { id: "theme-files", section: "appearance", label: "Import… / Export", help: "Read or save a Gyrus theme file (.json)." },
  { id: "theme-tokens", section: "appearance", label: "Tokens",
    help: "page well card hover border text bright muted accent Working ok Send, remote on warn Your turn err Permission" },
];

/** The token table's captions (the export's), for the token names. */
const TOKEN_LABEL: Partial<Record<TokenName, string>> = {
  accent: "accent · Working", ok: "ok · Send, remote on", warn: "warn · Your turn", err: "err · Permission",
};
const TOKEN_SAVE_MS = 250;
const SURFACES = new Set<TokenName>(["page", "well", "card", "hover", "border"]); // drawn with an outline

/** Settings › Appearance › Theme: the grid (a click applies), custom themes, import and export. */
export function ThemeCard({ focus }: CardProps) {
  const { settings, update } = useSettings();
  const { pick } = useThemePreview();
  const custom = settings.customThemes;
  const applied = resolveTheme(settings.theme, custom);
  const isCustom = custom.some((t) => t.name === applied.name);
  // Opened from the theme chip's "Duplicate and edit this theme…": the copy is applied, its name ready to type.
  const [renaming, setRenaming] = useState(focus === "theme-rename");
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  // Token edits apply live on every input event; the write to disk is throttled (and flushed when the picker
  // closes, before any other theme change, and when the card goes away).
  const [tokenSaver] = useState(() => throttleTrailing((customThemes: Theme[]) => update({ customThemes }), TOKEN_SAVE_MS));
  useEffect(() => () => tokenSaver.flush(), [tokenSaver]);
  const editToken = (k: TokenName, value: string) => {
    const customThemes = setToken(custom, applied.name, k, value);
    update({ customThemes }, { save: false });
    tokenSaver.push(customThemes);
  };

  const duplicate = () => {
    tokenSaver.flush();
    const copy = duplicateTheme(applied, custom);
    update({ customThemes: [...custom, copy], theme: copy.name });
    setError(null);
    setRenaming(true);
  };
  const rename = (name: string) => {
    tokenSaver.flush();
    setRenaming(false);
    update(renameTheme(custom, settings.theme, applied.name, name));
  };
  const remove = () => {
    tokenSaver.flush();
    setRenaming(false);
    update(deleteTheme(custom, settings.theme, applied.name));
  };
  const importFile = async (file: File | undefined) => {
    if (!file) return;
    tokenSaver.flush();
    const r = parseThemeFile(await file.text(), custom);
    if ("error" in r) return setError(r.error);
    setError(null);
    update({ customThemes: [...custom, r.theme], theme: r.theme.name });
  };
  const exportFile = () => {
    const url = URL.createObjectURL(new Blob([themeFile(applied)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = themeFileName(applied);
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return (
    <section className="set-card" aria-labelledby="h-theme" data-card="theme">
      <div className="set-card-head">
        <h2 id="h-theme">Theme</h2>
        <div className="set-actions">
          <button type="button" className="set-btn" onClick={() => fileRef.current?.click()}>Import…</button>
          <button type="button" className="set-btn set-btn-strong" onClick={duplicate}>Duplicate and edit</button>
        </div>
        <input ref={fileRef} type="file" accept=".json,application/json" hidden aria-hidden tabIndex={-1}
          onChange={(e) => { void importFile(e.currentTarget.files?.[0]); e.currentTarget.value = ""; }} />
      </div>
      <ThemeGrid themes={allThemes(custom)} applied={settings.theme}
        onPick={(n) => { pick(n); setRenaming(false); setError(null); }} />
      {error && <p className="set-error" role="alert">{error}</p>}
      <p className="set-help">Click a theme to apply it across the whole app. Built-in themes are read-only; Duplicate and edit saves a copy under a new name.</p>

      <div className="set-tokens">
        <div className="set-tokens-head">
          {renaming && isCustom ? (
            <NameInput initial={applied.name} onDone={rename} onCancel={() => setRenaming(false)} />
          ) : (
            <span className="set-label">Tokens · {applied.name}</span>
          )}
          <span className="set-sp" />
          {isCustom && !renaming && <button type="button" className="set-link" onClick={() => setRenaming(true)}>Rename</button>}
          {isCustom && <button type="button" className="set-link set-link-danger" onClick={remove}>Delete</button>}
          <button type="button" className="set-link" onClick={exportFile}>Export</button>
        </div>
        <div className="set-token-grid">
          {TOKEN_NAMES.map((k) => (
            <div key={k} className="set-token">
              {isCustom ? (
                <label className="set-swatch" data-surface={SURFACES.has(k) ? "" : undefined} style={{ background: applied[k] }}>
                  <input type="color" value={applied[k]} aria-label={`${k} color`}
                    onChange={(e) => editToken(k, e.currentTarget.value)} onBlur={tokenSaver.flush} />
                </label>
              ) : (
                <span className="set-swatch" data-surface={SURFACES.has(k) ? "" : undefined} style={{ background: applied[k] }} />
              )}
              <span className="set-token-name">{TOKEN_LABEL[k] ?? k}</span>
              <span className="set-token-hex">{applied[k].slice(1)}</span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

/** The inline name prompt: Enter or leaving it keeps the name; Esc cancels (and doesn't close the page). */
function NameInput({ initial, onDone, onCancel }: { initial: string; onDone: (name: string) => void; onCancel: () => void }) {
  const ref = useRef<HTMLInputElement>(null);
  const done = useRef(false);
  useEffect(() => { ref.current?.focus(); ref.current?.select(); }, []);
  const finish = (name: string | null) => {
    if (done.current) return;
    done.current = true;
    if (name === null) onCancel();
    else onDone(name);
  };
  return (
    <input ref={ref} className="set-name-input" aria-label="Theme name" defaultValue={initial} maxLength={60}
      onBlur={(e) => finish(e.currentTarget.value)}
      onKeyDown={(e) => {
        if (e.key === "Enter") { e.preventDefault(); finish(e.currentTarget.value); }
        else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finish(null); }
      }} />
  );
}
