
export type Choice<T extends string> = { value: T; label: string };

/** A row of radio buttons drawn as a segmented control (Corners, Density, the alert style, Animations). */
export function Segmented<T extends string>({ label, value, choices, onChange }: {
  label: string; value: T | null; choices: readonly Choice<T>[]; onChange: (v: T) => void;
}) {
  return (
    <div className="set-seg" role="radiogroup" aria-label={label}>
      {choices.map((c) => (
        <button key={c.value} type="button" role="radio" aria-checked={c.value === value} onClick={() => onChange(c.value)}>{c.label}</button>
      ))}
    </div>
  );
}

/** A native select drawn like the other controls. Its own list handles Esc, so the page stays open. */
export function SelectBox({ label, id, value, options, onChange, disabled }: {
  label?: string; id?: string; value: string; options: readonly { value: string; label: string }[];
  onChange: (v: string) => void; disabled?: boolean;
}) {
  return (
    <select className="set-select" id={id} aria-label={label} value={value} disabled={disabled} onChange={(e) => onChange(e.currentTarget.value)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}

