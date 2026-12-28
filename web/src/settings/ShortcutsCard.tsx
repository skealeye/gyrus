import { SHORTCUTS, SHORTCUTS_NOTE, TERMINAL_SHORTCUTS } from "../ui/shortcuts";
import type { SettingEntry } from "./search";
import type { CardProps } from "./sections";

const ROWS = [...SHORTCUTS, ...TERMINAL_SHORTCUTS];

export const SHORTCUTS_ENTRIES: SettingEntry[] = [
  { id: "shortcuts", section: "shortcuts", label: "Keyboard shortcuts", help: `${ROWS.map((r) => `${r.keys} ${r.description}`).join(". ")}. ${SHORTCUTS_NOTE}` },
];

/** Settings › Keyboard shortcuts: a read-only list from the table the key handler uses. */
export function ShortcutsCard(_props: CardProps) {
  return (
    <section className="set-card" aria-labelledby="h-shortcuts" data-card="shortcuts">
      <h2 id="h-shortcuts">Gyrus shortcuts</h2>
      <dl className="set-keys">
        {ROWS.map((r) => (
          <div key={r.id} className="set-key-row">
            <dt><kbd>{r.keys}</kbd></dt>
            <dd>{r.description}</dd>
          </div>
        ))}
      </dl>
      <p className="set-help">{SHORTCUTS_NOTE}</p>
    </section>
  );
}
