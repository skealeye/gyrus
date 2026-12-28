import { useRef, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";
import { GRID_GAP, type Grid, type Zone } from "../layout/layouts";
import { DRAG_MIN, dividerSegments, dragTracks, trackSpan, type Axis } from "../layout/resize";

const KEY_STEP_PX = 24;

/**
 * Drag handles over the gaps between tiles: drag to resize the columns or rows either side, double-click to reset the
 * layout's sizes. Positioned with calc() from the track weights, so they follow the field without measuring it.
 */
export function Dividers({ g, zones, onResize, onReset }: {
  g: Grid;
  zones: readonly (Zone | null)[];
  onResize: (axis: Axis, weights: number[]) => void;
  onReset: () => void;
}) {
  const drag = useRef<{ axis: Axis; i: number; at: number; start: number[]; px: number } | null>(null);
  /** The field's length on an axis: a divider's parent is the .field grid. */
  const fieldPx = (el: HTMLElement, axis: Axis) => {
    const r = el.parentElement?.getBoundingClientRect();
    return r ? (axis === "cols" ? r.width : r.height) : 0;
  };
  const minPx = (axis: Axis) => DRAG_MIN[axis];
  /** Where each tile sits along an axis, so tracks one tile spans share its minimum (a tile filling 3 empty slots is one pane). */
  const spans = (axis: Axis) => zones.flatMap((z) => (z ? [axis === "cols" ? { start: z.c, n: z.cs } : { start: z.r, n: z.rs }] : []));
  const down = (e: PointerEvent<HTMLDivElement>, axis: Axis, i: number) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { axis, i, at: axis === "cols" ? e.clientX : e.clientY, start: g[axis], px: fieldPx(e.currentTarget, axis) };
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d) return;
    onResize(d.axis, dragTracks(d.start, d.i, (d.axis === "cols" ? e.clientX : e.clientY) - d.at, d.px, minPx(d.axis), spans(d.axis)));
  };
  const up = (e: PointerEvent<HTMLDivElement>) => {
    drag.current = null;
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
  };
  const key = (e: KeyboardEvent<HTMLDivElement>, axis: Axis, i: number) => {
    const dir = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[e.key];
    if (!dir || (axis === "cols") !== (e.key === "ArrowLeft" || e.key === "ArrowRight")) return;
    e.preventDefault();
    onResize(axis, dragTracks(g[axis], i, dir * KEY_STEP_PX, fieldPx(e.currentTarget, axis), minPx(axis), spans(axis)));
  };

  return (
    <>
      {dividerSegments(g, zones).map(({ axis, i, from, to }) => {
        const across = trackSpan(g[axis], 0, i); // the line sits just after track i
        const along = trackSpan(g[axis === "cols" ? "rows" : "cols"], from, to);
        const style: CSSProperties = axis === "cols"
          ? { left: across.size, width: GRID_GAP, top: along.start, height: along.size }
          : { top: across.size, height: GRID_GAP, left: along.start, width: along.size };
        return (
          <div key={`${axis}${i}:${from}`} className="divider" data-axis={axis} style={style} role="separator" tabIndex={0}
            aria-orientation={axis === "cols" ? "vertical" : "horizontal"}
            title="Drag to resize, double-click to reset" aria-label={axis === "cols" ? "Resize columns" : "Resize rows"}
            onPointerDown={(e) => down(e, axis, i)} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
            onLostPointerCapture={() => { drag.current = null; }} onDoubleClick={onReset} onKeyDown={(e) => key(e, axis, i)} />
        );
      })}
    </>
  );
}
