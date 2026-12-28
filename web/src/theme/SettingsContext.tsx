import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { ITheme } from "@xterm/xterm";
import { deriveVars, terminalTheme } from "./derive";
import { fontVars } from "./fonts";
import { DEFAULT_SETTINGS, applyVars, cacheVars, loadOutcome, readSettings, savedWindowBackground, shouldCacheVars, resolveTheme, windowBackgroundPatch, type Settings } from "./settings";
import { seedPatch } from "../snippets/model";
import { applyMotionPref, cacheMotion } from "../ui/motion";
import { applyStyleAttrs, cacheStyles } from "../settings/styles";

type SettingsApi = {
  settings?: () => Promise<unknown>;
  update_settings?: (patch: Record<string, unknown>) => Promise<unknown>;
};
const desktopApi = (): SettingsApi | undefined => (window as { pywebview?: { api?: SettingsApi } }).pywebview?.api;
const inDesktop = () => !!(window as { pywebview?: unknown }).pywebview || !!(window as { chrome?: { webview?: unknown } }).chrome?.webview;
const isUnreadable = (x: unknown) => !!x && typeof x === "object" && (x as { unreadable?: unknown }).unreadable === true;

export type SettingsContextValue = {
  settings: Settings;
  /** Applies a change at once and saves it (not saved when settings.json was unreadable at launch: then it lasts this session only). */
  update: (patch: Partial<Settings>, opts?: { save?: boolean }) => void; // save: false applies without writing (a drag in progress)
  /** Shows a theme across the app without saving it; null restores the applied one. */
  preview: (themeName: string | null) => void;
  /** The theme being previewed, or null. */
  previewing: string | null;
  /** The CSS variables now on <html> (the previewed theme while previewing). */
  vars: Record<string, string>;
  /** The xterm theme to use now. */
  terminalTheme: ITheme;
  /** True when settings.json could not be read: changes are kept for this session only. */
  sessionOnly: boolean;
};

const computeVars = (s: Settings, themeName: string) => deriveVars(resolveTheme(themeName, s.customThemes), { accent: s.accent });
const computeTerm = (s: Settings, vars: Record<string, string>): ITheme => {
  const scheme = s.terminalScheme ? s.schemes.find((x) => x.name === s.terminalScheme) : undefined;
  return terminalTheme(scheme ?? vars);
};

const DEFAULT_VARS = computeVars(DEFAULT_SETTINGS, DEFAULT_SETTINGS.theme);
const DEFAULT_VALUE: SettingsContextValue = {
  settings: DEFAULT_SETTINGS, update: () => {}, preview: () => {}, previewing: null, vars: DEFAULT_VARS,
  terminalTheme: computeTerm(DEFAULT_SETTINGS, DEFAULT_VARS), sessionOnly: false,
};

const Ctx = createContext<SettingsContextValue>(DEFAULT_VALUE);
/** Settings, live. Outside a provider (tests) it returns the defaults and ignores updates. */
export const useSettings = () => useContext(Ctx);

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<Settings>(DEFAULT_SETTINGS);
  const [previewName, setPreviewName] = useState<string | null>(null);
  const [ready, setReady] = useState(() => !inDesktop()); // in the desktop window, keep the cached look until the saved settings arrive
  const [sessionOnly, setSessionOnly] = useState(false);
  const sessionOnlyRef = useRef(false);
  const windowBgRef = useRef<string | null>(null); // the windowBackground in settings.json

  useEffect(() => {
    if (ready) return;
    let stop = false;
    const load = () => {
      const api = desktopApi();
      if (!api?.settings) return false;
      const done = (result: unknown) => {
        if (stop) return;
        const o = loadOutcome(result);
        windowBgRef.current = savedWindowBackground(result);
        if (o.sessionOnly) {
          sessionOnlyRef.current = true;
          setSessionOnly(true);
        } else if (o.patch) {
          api.update_settings?.(o.patch)?.catch(() => {});
        }
        setSettings(o.settings);
        setReady(true);
      };
      api.settings().then(done, (e) => done(e instanceof Error ? e : new Error(String(e))));
      return true;
    };
    if (load()) return () => { stop = true; };
    window.addEventListener("pywebviewready", load, { once: true });
    return () => { stop = true; window.removeEventListener("pywebviewready", load); };
  }, [ready]);

  const shownTheme = previewName ?? settings.theme;
  const vars = useMemo(() => computeVars(settings, shownTheme), [settings, shownTheme]);
  const term = useMemo(() => computeTerm(settings, vars), [settings, vars]);

  const fonts = useMemo(() => fontVars(settings), [settings.uiFont, settings.textSize, settings.monoFont]); // eslint-disable-line react-hooks/exhaustive-deps
  useLayoutEffect(() => {
    if (!ready) return;
    const all = { ...vars, ...fonts }; // fonts are part of the cached look so the first paint has the right text size
    applyVars(all);
    const o = { sessionOnly, previewing: previewName !== null };
    if (shouldCacheVars(o)) cacheVars(all);
    const bg = inDesktop() ? windowBackgroundPatch(vars, windowBgRef.current, o) : null; // the window opens in this color next launch
    if (bg && !sessionOnlyRef.current) {
      windowBgRef.current = bg.windowBackground;
      desktopApi()?.update_settings?.(bg)?.catch(() => {});
    }
  }, [ready, vars, fonts, previewName, sessionOnly]);
  useLayoutEffect(() => {
    if (!ready) return;
    applyMotionPref(settings.motion);
    if (!sessionOnly) cacheMotion(settings.motion);
  }, [ready, settings.motion, sessionOnly]);

  useLayoutEffect(() => {
    if (!ready) return;
    applyStyleAttrs(settings);
    if (!sessionOnly) cacheStyles(settings);
  }, [ready, settings.frame, settings.corners, settings.density, settings.alert, sessionOnly]); // eslint-disable-line react-hooks/exhaustive-deps

  const seededRef = useRef(false);
  useEffect(() => {
    if (!ready || sessionOnly || seededRef.current) return;
    const patch = seedPatch(settings);
    seededRef.current = true;
    if (patch) update(patch);
  }, [ready, sessionOnly, settings]); // eslint-disable-line react-hooks/exhaustive-deps

  const update = useCallback((patch: Partial<Settings>, opts?: { save?: boolean }) => {
    setSettings((cur) => readSettings({ ...cur, ...patch }));
    if (sessionOnlyRef.current || opts?.save === false) return;
    desktopApi()?.update_settings?.(patch as Record<string, unknown>)?.then((stored) => {
      if (isUnreadable(stored)) { sessionOnlyRef.current = true; setSessionOnly(true); }
    }).catch(() => {});
  }, []);
  const preview = useCallback((name: string | null) => setPreviewName(name), []);

  const value = useMemo(() => ({ settings, update, preview, previewing: previewName, vars, terminalTheme: term, sessionOnly }),
    [settings, update, preview, previewName, vars, term, sessionOnly]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
