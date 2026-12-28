import { useEffect, useRef, useState } from "react";
import { useSettings } from "../theme/SettingsContext";
import { ACCENT_SWATCHES } from "../theme/accents";
import { resolveTheme, validScheme } from "../theme/settings";
import type { TerminalScheme } from "../theme/derive";
import { SWATCHES } from "../tiles/tileModel";
import { throttleTrailing } from "./overlayKeys";
import { SelectBox } from "./controls";
import type { SettingEntry } from "./search";
import type { CardProps } from "./sections";

export const COLORS_ENTRIES: SettingEntry[] = [
  { id: "colors", section: "appearance", label: "Colors",
    help: "Global accent: Theme accent, a swatch or a custom color. Accent also colors Working. Warn, err and ok stay with the theme so alerts never change meaning." },
  { id: "colors-project", section: "appearance", label: "Project colors",
    help: "Each project gets one of these colors. Change one from a tile's right-click menu." },
  { id: "colors-terminal", section: "appearance", label: "Terminal color scheme",
    help: "Match theme, or import a scheme from Windows Terminal." },
];

const ACCENT_SAVE_MS = 250;
type WtApi = { wt_schemes?: () => Promise<unknown> };
const wtApi = (): WtApi | undefined => (window as { pywebview?: { api?: WtApi } }).pywebview?.api;

/** The Windows Terminal schemes available to import: [] when Windows Terminal is absent, unreadable or this isn't the desktop app. */
async function loadWtSchemes(): Promise<TerminalScheme[]> {
  try {
    const r = await wtApi()?.wt_schemes?.();
    return Array.isArray(r) ? r.filter(validScheme) : [];
  } catch {
    return [];
  }
}

type Eight = { black?: string; red?: string; green?: string; yellow?: string; blue?: string; magenta?: string; purple?: string; cyan?: string; white?: string };
const eight = (c: Eight) => [c.black, c.red, c.green, c.yellow, c.blue, c.magenta ?? c.purple, c.cyan, c.white];

/** The 8 base colors of a terminal scheme (data, drawn inline). */
function SchemeStrip({ colors, label }: { colors: (string | undefined)[]; label?: string }) {
  return (
    <div className="set-scheme-strip" role="img" aria-label={label ?? "Terminal colors"}>
      {colors.map((c, i) => <span key={i} style={{ background: c }} />)}
    </div>
  );
}

/** Settings › Appearance › Colors: global accent, project colors (display only) and the terminal color scheme. */
export function ColorsCard(_props: CardProps) {
  const { settings, update, terminalTheme } = useSettings();
  const themeAccent = resolveTheme(settings.theme, settings.customThemes).accent;
  const isSwatch = (c: string | null) => c !== null && ACCENT_SWATCHES.some((s) => s.color.toLowerCase() === c.toLowerCase());
  const custom = settings.accent !== null && !isSwatch(settings.accent);
  // The color input fires on every drag step: apply live, save at most every 250 ms (and when it ends).
  const [accentSaver] = useState(() => throttleTrailing((accent: string) => update({ accent }), ACCENT_SAVE_MS));
  useEffect(() => () => accentSaver.flush(), [accentSaver]);

  const [available, setAvailable] = useState<TerminalScheme[] | null>(null); // null until Windows Terminal has been asked
  const [picking, setPicking] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let stop = false;
    const ask = () => { void loadWtSchemes().then((s) => { if (!stop) setAvailable(s); }); };
    if (wtApi()?.wt_schemes) ask();
    else { setAvailable([]); window.addEventListener("pywebviewready", ask, { once: true }); }
    return () => { stop = true; window.removeEventListener("pywebviewready", ask); };
  }, []);
  useEffect(() => { if (picking) listRef.current?.querySelector<HTMLElement>("button")?.focus(); }, [picking]);

  const importScheme = (s: TerminalScheme) => {
    update({ schemes: [...settings.schemes.filter((x) => x.name !== s.name), s], terminalScheme: s.name });
    setPicking(false);
  };
  const removeScheme = (name: string) =>
    update({ schemes: settings.schemes.filter((x) => x.name !== name), ...(settings.terminalScheme === name ? { terminalScheme: null } : {}) });
  const chosen = settings.terminalScheme && settings.schemes.some((x) => x.name === settings.terminalScheme) ? settings.terminalScheme : "";
  const none = available !== null && available.length === 0;

  return (
    <section className="set-card" aria-labelledby="h-colors" data-card="colors">
      <h2 id="h-colors">Colors</h2>
      <div className="set-group">
        <span className="set-field-label">Global accent</span>
        <div className="set-accents" role="radiogroup" aria-label="Global accent">
          <button type="button" role="radio" aria-checked={settings.accent === null} aria-label="Theme accent" title="Theme accent"
            className="set-dot" style={{ background: themeAccent }} onClick={() => { accentSaver.flush(); update({ accent: null }); }} />
          {ACCENT_SWATCHES.map((s) => (
            <button key={s.name} type="button" role="radio" aria-checked={settings.accent?.toLowerCase() === s.color} aria-label={s.name} title={s.name}
              className="set-dot" style={{ background: s.color }} onClick={() => { accentSaver.flush(); update({ accent: s.color }); }} />
          ))}
          <label className="set-btn set-custom" data-on={custom ? "" : undefined}>
            {custom && <span className="set-custom-dot" style={{ background: settings.accent! }} aria-hidden />}
            Custom…
            <input type="color" aria-label="Custom accent color" value={settings.accent ?? themeAccent}
              onChange={(e) => { const accent = e.currentTarget.value; update({ accent }, { save: false }); accentSaver.push(accent); }}
              onBlur={accentSaver.flush} />
          </label>
        </div>
        <span className="set-help">Accent also colors Working. Warn, err and ok stay with the theme so alerts never change meaning.</span>
      </div>

      <div className="set-group set-ruled">
        <span className="set-field-label">Project colors</span>
        <div className="set-projects">
          {SWATCHES.map((c) => <span key={c} style={{ background: c }} />)}
        </div>
        <span className="set-help">Each project gets one of these colors. Change one from a tile's right-click menu.</span>
      </div>

      <div className="set-group set-ruled">
        <label className="set-field-label" htmlFor="c-term">Terminal color scheme</label>
        <div className="set-row-wrap">
          <SelectBox id="c-term" value={chosen} onChange={(v) => update({ terminalScheme: v || null })}
            options={[{ value: "", label: "Match theme" }, ...settings.schemes.map((s) => ({ value: s.name, label: s.name }))]} />
          <button type="button" className="set-btn set-btn-tall" disabled={available === null || none} aria-expanded={picking}
            onClick={() => setPicking((p) => !p)}>Import from Windows Terminal…</button>
        </div>
        {none && <span className="set-help">No Windows Terminal color schemes were found on this computer.</span>}
        {picking && available && (
          <div ref={listRef} className="set-wt-list" role="group" aria-label="Windows Terminal color schemes"
            onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setPicking(false); } }}>
            {available.map((s) => (
              <button key={s.name} type="button" className="set-wt-item" onClick={() => importScheme(s)}>
                <span className="set-wt-name">{s.name}</span>
                <SchemeStrip colors={eight(s)} label={`${s.name} colors`} />
              </button>
            ))}
          </div>
        )}
        <SchemeStrip colors={eight(terminalTheme)} />
        {settings.schemes.length > 0 && (
          <ul className="set-imported" aria-label="Imported schemes">
            {settings.schemes.map((s) => (
              <li key={s.name}>
                <span className="set-wt-name">{s.name}</span>
                <button type="button" className="set-link set-link-danger" aria-label={`Remove ${s.name}`} onClick={() => removeScheme(s.name)}>Remove</button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
