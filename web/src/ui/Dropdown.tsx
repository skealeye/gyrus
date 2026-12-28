import { useId, useLayoutEffect, useRef, useState } from "react";
import { dropdownKey } from "./dropdownKeys";
import "./Dropdown.css";

export interface DropdownOption { value: string; label: string }

interface Props {
  label: string; // muted caption inside the button, e.g. "Model"
  shown: string; // the value text the button shows (may be a pending label)
  options: readonly DropdownOption[];
  selected: string | null; // ticked in the open list
  onChoose: (value: string) => void;
  footer?: string; // a muted line under the options
  placement?: "up" | "down";
  pending?: boolean;
  note?: string; // shown in the tooltip above the footer, e.g. why a change is pending
  disabled?: boolean;
  divider?: { before: number; label: string }; // a caption row above options[before] (not an option)
}

/** A small listbox dropdown. Focus stays on the button; the arrows move the highlight, Enter picks, Esc closes. */
export function Dropdown({ label, shown, options, selected, onChoose, footer, placement = "up", pending, note, disabled, divider }: Props) {
  const id = useId();
  const [state, setState] = useState({ open: false, active: 0 });
  const selIndex = options.findIndex((o) => o.value === selected);
  const menuRef = useRef<HTMLDivElement>(null);
  // Keep the open menu inside the tile (it clips): shift it left when it would run past the right edge, and cap its
  // width and height to the room there. A narrow tile's controls wrap, so a menu can start near the right edge.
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
  }, [state.open, placement]);
  const choose = (i: number) => {
    setState({ open: false, active: i });
    const o = options[i];
    if (o) onChoose(o.value);
  };
  return (
    <div className="dd" data-placement={placement}>
      <button type="button" className="dd-btn" aria-haspopup="listbox" aria-expanded={state.open} aria-controls={`${id}-list`}
        aria-activedescendant={state.open ? `${id}-${state.active}` : undefined} disabled={disabled}
        data-pending={pending ? "" : undefined} title={[note, footer].filter(Boolean).join("\n") || undefined}
        onClick={() => setState((s) => (s.open ? { ...s, open: false } : { open: true, active: selIndex >= 0 ? selIndex : 0 }))}
        onBlur={() => setState((s) => ({ ...s, open: false }))}
        onKeyDown={(e) => {
          const r = dropdownKey(state, e.key, options.length, selIndex);
          if (r.handled) { e.preventDefault(); e.stopPropagation(); }
          if (r.choose !== undefined) choose(r.choose);
          else setState(r.state);
        }}>
        <span className="dd-label">{label}</span>
        <span className="dd-value">{shown}</span>
        <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </button>
      {state.open && (
        <div ref={menuRef} className="dd-menu">
          <ul id={`${id}-list`} role="listbox" aria-label={label}>
            {options.map((o, i) => [
              divider && divider.before === i && i > 0 && (
                <li key={`${o.value}-divider`} role="presentation" className="dd-divider" onMouseDown={(e) => e.preventDefault()}>{divider.label}</li>
              ),
              <li key={o.value} id={`${id}-${i}`} role="option" aria-selected={o.value === selected} data-active={i === state.active ? "" : undefined}
                onMouseDown={(e) => e.preventDefault() /* keep focus on the button */} onMouseEnter={() => setState({ open: true, active: i })}
                onClick={() => choose(i)}>
                <span className="dd-check" aria-hidden="true">{o.value === selected ? "✓" : ""}</span>{o.label}
              </li>,
            ])}
          </ul>
          {footer && <div className="dd-footer">{footer}</div>}
        </div>
      )}
    </div>
  );
}
