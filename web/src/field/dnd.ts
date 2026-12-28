/** Drag and drop on the field: what a drop would do, as the dashed target label says it. Pure. */
import type { Key, Placement } from "../layout/placement";

/** Our own drag type: a plain-text payload could be dropped into a terminal and typed to Claude. */
export const DRAG_MIME = "application/x-gyrus-session";

/** The dashed label over slot `slot` while `dragKey` is dragged: "" (own slot, nothing dragged), "Place here" or "Swap with <name>". */
export function dropLabel(p: Placement, dragKey: Key | null, slot: number, names: Record<Key, string>): "" | "Place here" | `Swap with ${string}` {
  if (dragKey === null || p.slots.indexOf(dragKey) === slot) return "";
  const there = p.slots[slot] ?? null;
  return there === null ? "Place here" : `Swap with ${names[there] ?? "session"}`;
}

/** Only a field tile can be dropped on the sideline (sends it back there). */
export function canDropOnSideline(p: Placement, dragKey: Key | null): boolean {
  return dragKey !== null && p.slots.includes(dragKey);
}

/** The session key carried by a drag, or null when the drag isn't one of ours (a file, text from elsewhere). */
export function readDragKey(dt: { types: readonly string[]; getData: (type: string) => string } | null): Key | null {
  if (!dt || !Array.from(dt.types).includes(DRAG_MIME)) return null;
  const n = Number.parseInt(dt.getData(DRAG_MIME), 10);
  return Number.isFinite(n) ? n : null;
}

/** `next`, but in the order of `frozen` (what was on screen when the drag started), new keys appended. */
export function stableOrder(frozen: readonly Key[] | null, next: readonly Key[]): Key[] {
  if (!frozen) return [...next];
  const now = new Set(next);
  const kept = frozen.filter((k) => now.has(k));
  const had = new Set(kept);
  return [...kept, ...next.filter((k) => !had.has(k))];
}
