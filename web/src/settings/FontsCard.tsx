import { useSettings } from "../theme/SettingsContext";
import { MAX_FONT, MIN_FONT } from "../theme/fonts";
import type { TextSize } from "../theme/settings";
import { SelectBox } from "./controls";
import type { SettingEntry } from "./search";
import type { CardProps } from "./sections";

export const FONTS_ENTRIES: SettingEntry[] = [
  { id: "fonts", section: "appearance", label: "Fonts",
    help: "Interface font and text size, terminal font and size, with a live preview. Ctrl+scroll over a tile zooms only that tile's terminal. Ctrl+0 resets it." },
];

const UI_FONTS = [
  { value: "Segoe UI Variable", label: "Segoe UI Variable" },
  { value: "Segoe UI", label: "Segoe UI" },
  { value: "system-ui", label: "System" },
];
const MONO_FONTS = ["Cascadia Code", "JetBrains Mono", "Consolas"].map((f) => ({ value: f, label: f }));
const TEXT_SIZES: { value: TextSize; label: string }[] = [
  { value: "small", label: "Small" }, { value: "normal", label: "Normal" }, { value: "large", label: "Large" }, { value: "larger", label: "Larger" },
];
const TERM_SIZES = [10, 11, 12, 13, 14, 15, 16, 18, 20, 22, 24];

const withCurrent = <T extends { value: string; label: string }>(opts: T[], value: string): { value: string; label: string }[] =>
  opts.some((o) => o.value === value) ? opts : [...opts, { value, label: value }];

/** Settings › Appearance › Fonts: interface and terminal fonts, with a preview that uses them. */
export function FontsCard(_props: CardProps) {
  const { settings, update } = useSettings();
  const sizes = [...new Set([...TERM_SIZES, settings.monoSize])].filter((n) => n >= MIN_FONT && n <= MAX_FONT).sort((a, b) => a - b);
  return (
    <section className="set-card" aria-labelledby="h-fonts" data-card="fonts">
      <h2 id="h-fonts">Fonts</h2>
      <div className="set-font-grid">
        <label htmlFor="f-ui">Interface</label>
        <SelectBox id="f-ui" value={settings.uiFont} options={withCurrent(UI_FONTS, settings.uiFont)} onChange={(uiFont) => update({ uiFont })} />
        <SelectBox label="Interface size" value={settings.textSize} options={TEXT_SIZES} onChange={(v) => update({ textSize: v as TextSize })} />
        <label htmlFor="f-term">Terminal</label>
        <SelectBox id="f-term" value={settings.monoFont} options={withCurrent(MONO_FONTS, settings.monoFont)} onChange={(monoFont) => update({ monoFont })} />
        <SelectBox label="Terminal size" value={String(settings.monoSize)} options={sizes.map((n) => ({ value: String(n), label: `${n} px` }))}
          onChange={(v) => update({ monoSize: Number(v) })} />
      </div>
      <div className="set-font-preview" aria-label="Font preview" style={{ fontSize: settings.monoSize }}>
        <span className="set-pv-accent">›</span> run the tests and fix failures{"\n"}
        <span className="set-pv-ok">●</span> Bash npm test   <span className="set-pv-muted">⎿ 112 passed · 0 failed</span>
      </div>
      <p className="set-help">Ctrl+scroll over a tile zooms only that tile's terminal. Ctrl+0 resets it.</p>
    </section>
  );
}
