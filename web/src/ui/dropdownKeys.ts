// Keyboard model of a listbox dropdown. Focus stays on its button; `active` is the highlighted option.
export type DropState = { open: boolean; active: number };
export type KeyResult = { state: DropState; handled: boolean; choose?: number };

/**
 * `handled` means the caller must preventDefault and stopPropagation, so the key (Esc above all) never
 * reaches the terminal or the app's shortcuts. `choose` is the option index picked with Enter / Space.
 */
export function dropdownKey(s: DropState, key: string, count: number, selected: number): KeyResult {
  if (!s.open) {
    if (key === "ArrowDown" || key === "ArrowUp" || key === "Enter" || key === " ") {
      return { state: { open: true, active: selected >= 0 && selected < count ? selected : 0 }, handled: true };
    }
    return { state: s, handled: false };
  }
  const last = Math.max(0, count - 1);
  switch (key) {
    case "ArrowDown": return { state: { open: true, active: Math.min(s.active + 1, last) }, handled: true };
    case "ArrowUp": return { state: { open: true, active: Math.max(s.active - 1, 0) }, handled: true };
    case "Home": return { state: { open: true, active: 0 }, handled: true };
    case "End": return { state: { open: true, active: last }, handled: true };
    case "Enter":
    case " ": return { state: { open: false, active: s.active }, handled: true, choose: s.active };
    case "Escape": return { state: { open: false, active: s.active }, handled: true };
    case "Tab": return { state: { open: false, active: s.active }, handled: false };
    default: return { state: s, handled: false };
  }
}
