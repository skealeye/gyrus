import { useCallback, useEffect, useRef } from "react";
import { useSettings } from "../theme/SettingsContext";
import { BUILTIN_THEMES, type Theme } from "../theme/themes";
import { stepPreview, type PreviewEvent } from "./themeModel";

/** Every theme in grid order: the built-ins, then the custom ones. */
export const allThemes = (custom: Theme[]): Theme[] => [...BUILTIN_THEMES.filter((b) => !custom.some((c) => c.name === b.name)), ...custom];

/**
 * Theme choice wired to the settings: `pick` applies (the page uses only that), and `escape()` which restores a
 * preview first and returns true only when nothing was previewed (the caller then closes). Any preview ends on unmount.
 */
export function useThemePreview() {
  const { settings, update, preview, previewing } = useSettings();
  const now = useRef({ applied: settings.theme, previewing });
  now.current = { applied: settings.theme, previewing };
  const step = useCallback((e: PreviewEvent) => {
    const s = stepPreview(now.current.previewing, e, now.current.applied);
    if (s.apply !== undefined) update({ theme: s.apply });
    if (s.previewing !== now.current.previewing) preview(s.previewing);
    now.current.previewing = s.previewing;
    return !!s.close;
  }, [preview, update]);
  useEffect(() => () => preview(null), [preview]);
  return {
    hover: useCallback((name: string) => { step({ type: "hover", name }); }, [step]),
    leave: useCallback(() => { step({ type: "leave" }); }, [step]),
    pick: useCallback((name: string) => { step({ type: "pick", name }); }, [step]),
    escape: useCallback(() => step({ type: "escape" }), [step]),
  };
}

type Props = {
  themes: Theme[];
  applied: string;
  onPick: (name: string) => void;
  autoFocus?: boolean; // focus the applied card on mount (the popover)
};

/** The 5-column theme grid; a click applies a theme. Each card's mini preview is drawn from the theme's own values (data, not app colors). */
export function ThemeGrid({ themes, applied, onPick, autoFocus }: Props) {
  const appliedRef = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (autoFocus) appliedRef.current?.focus({ preventScroll: true }); }, [autoFocus]);
  return (
    <div className="theme-grid">
      {themes.map((t) => (
        <button key={t.name} type="button" className="theme-card" aria-pressed={t.name === applied} ref={t.name === applied ? appliedRef : undefined}
          title={t.name} onClick={() => onPick(t.name)}>
          <span className="theme-mini" style={{ background: t.page, borderColor: t.border }} aria-hidden>
            <span className="theme-mini-bar" style={{ background: t.card }} />
            <span className="theme-mini-dots">
              {[t.accent, t.ok, t.warn, t.err].map((c, i) => <span key={i} style={{ background: c }} />)}
            </span>
          </span>
          <span className="theme-name">{t.name}</span>
        </button>
      ))}
    </div>
  );
}
