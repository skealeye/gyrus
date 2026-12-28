import type { TileProps } from "./Tile";

/** Tile props compared one by one, except `drag` and `waiting`, which the parent builds anew each render and are compared by content. */
export function tilePropsEqual(a: TileProps, b: TileProps): boolean {
  const ak = Object.keys(a) as (keyof TileProps)[];
  const bk = Object.keys(b) as (keyof TileProps)[];
  if (ak.length !== bk.length) return false;
  for (const k of bk) {
    if (k === "drag") {
      const x = a.drag, y = b.drag;
      if (x !== y && (!x || !y || x.enabled !== y.enabled || x.dragging !== y.dragging || x.onStart !== y.onStart || x.onEnd !== y.onEnd)) return false;
    } else if (k === "waiting") {
      const x = a.waiting, y = b.waiting;
      if (x !== y && (!x || !y || x.count !== y.count || x.color !== y.color)) return false;
    } else if (!Object.is(a[k], b[k])) return false;
  }
  return true;
}
