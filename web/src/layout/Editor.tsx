import { useRef, useState, type PointerEvent } from "react";
import { gridArea } from "../field/fieldState";
import { MAX_NAME, MAX_TRACKS, addZone, clearZones, evenSizes, fillCells, removeZone, setTrackCount, type Layout } from "./layouts";
import { dividerStops, dragTrack, selZone } from "./galleryModel";
import { LayoutModal } from "./Gallery";
import "./layout.css";

type Cell = { c: number; r: number };
type Track = "cols" | "rows";

interface EditorProps {
  initial: Layout;
  onSave: (draft: Layout) => void; // refused (toast) with no slots: the editor stays open
  onCancel: () => void; // back to the gallery
  onClose: () => void; // Esc or the backdrop
}

const fr = (t: readonly number[]) => t.map((f) => `${f}fr`).join(" ");

/** The cell under the pointer (the canvas keeps the pointer captured, so hit-test by position). */
function cellAt(e: { clientX: number; clientY: number }): Cell | null {
  const el = document.elementsFromPoint(e.clientX, e.clientY).find((n) => n instanceof HTMLElement && n.classList.contains("ed-cell")) as HTMLElement | undefined;
  return el ? { c: Number(el.dataset.c), r: Number(el.dataset.r) } : null;
}

/**
 * The layout editor: name, column and row steppers (1–6), drag across cells to make a slot (it replaces any slot it
 * overlaps), ✕ removes a slot, drag the lines to resize, Fill every cell / Clear / Even sizes, and Save and use.
 */
export function Editor({ initial, onSave, onCancel, onClose }: EditorProps) {
  const [draft, setDraft] = useState<Layout>(initial);
  const [sel, setSel] = useState<{ a: Cell; b: Cell } | null>(null);
  const [dragging, setDragging] = useState<string | null>(null); // the divider being dragged, "cols-0"
  const canvasRef = useRef<HTMLDivElement>(null);
  const divDrag = useRef<{ key: Track; i: number; start: Layout; origin: number; size: number } | null>(null);

  const selected = sel ? selZone(sel.a, sel.b) : null;
  const inSel = (c: number, r: number) => !!selected && c >= selected.c && c < selected.c + selected.cs && r >= selected.r && r < selected.r + selected.rs;

  const onCanvasDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    const k = cellAt(e);
    if (!k) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    setSel({ a: k, b: k });
  };
  const onCanvasMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!sel) return;
    const k = cellAt(e);
    if (k && (k.c !== sel.b.c || k.r !== sel.b.r)) setSel({ a: sel.a, b: k });
  };
  const onCanvasUp = () => {
    if (!sel) return;
    setDraft((d) => addZone(d, selZone(sel.a, sel.b)));
    setSel(null);
  };

  const onDividerDown = (key: Track, i: number) => (e: PointerEvent<HTMLDivElement>) => {
    e.stopPropagation();
    const canvas = canvasRef.current;
    if (!canvas || e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    divDrag.current = { key, i, start: draft, origin: key === "cols" ? e.clientX : e.clientY, size: key === "cols" ? canvas.clientWidth : canvas.clientHeight };
    setDragging(`${key}-${i}`);
  };
  const onDividerMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = divDrag.current;
    if (!d) return;
    const pos = d.key === "cols" ? e.clientX : e.clientY;
    setDraft(dragTrack(d.start, d.key, d.i, pos - d.origin, d.size));
  };
  const onDividerUp = () => {
    divDrag.current = null;
    setDragging(null);
  };

  const stepper = (label: string, key: Track) => (
    <span className="ed-stepper">
      {label}{" "}
      <button className="btn" data-step={`${key}-`} aria-label={`Fewer ${label.toLowerCase()}`} disabled={draft[key].length <= 1}
        onClick={() => setDraft((d) => setTrackCount(d, key, d[key].length - 1))}>−</button>
      <b data-count={key}>{draft[key].length}</b>
      <button className="btn" data-step={`${key}+`} aria-label={`More ${label.toLowerCase()}`} disabled={draft[key].length >= MAX_TRACKS}
        onClick={() => setDraft((d) => setTrackCount(d, key, d[key].length + 1))}>+</button>
    </span>
  );

  const dividers = (key: Track) => dividerStops(draft[key]).map((at, i) => (
    <div key={`${key}-${i}`} className={`ed-divider ${key === "cols" ? "v" : "h"}`} data-divider={`${key}-${i}`}
      data-drag={dragging === `${key}-${i}` ? "" : undefined} style={key === "cols" ? { left: `${at}%` } : { top: `${at}%` }}
      onPointerDown={onDividerDown(key, i)} onPointerMove={onDividerMove} onPointerUp={onDividerUp} onPointerCancel={onDividerUp} />
  ));

  return (
    <LayoutModal label="Edit layout" onClose={onClose}>
      <h2>Edit layout</h2>
      <div className="ed-tools">
        <label htmlFor="ed-name">Name</label>
        <input id="ed-name" type="text" value={draft.name} maxLength={MAX_NAME} spellCheck={false}
          onChange={(e) => setDraft((d) => ({ ...d, name: e.target.value }))}
          onKeyDown={(e) => { if (e.key === "Enter") onSave(draft); }} />
        {stepper("Columns", "cols")}
        {stepper("Rows", "rows")}
        <button className="btn" onClick={() => setDraft(fillCells)}>Fill every cell</button>
        <button className="btn" onClick={() => setDraft(clearZones)}>Clear</button>
        <button className="btn" onClick={() => setDraft(evenSizes)}>Even sizes</button>
      </div>
      <div ref={canvasRef} className="ed-canvas" style={{ gridTemplateColumns: fr(draft.cols), gridTemplateRows: fr(draft.rows) }}
        onPointerDown={onCanvasDown} onPointerMove={onCanvasMove} onPointerUp={onCanvasUp} onPointerCancel={() => setSel(null)}>
        {draft.rows.map((_, r) => draft.cols.map((_, c) => (
          <div key={`cell-${c}-${r}`} className="ed-cell" data-c={c} data-r={r} data-sel={inSel(c, r) ? "" : undefined} style={{ gridArea: `${r + 1} / ${c + 1}` }} />
        )))}
        {/* Zones are kept in row-then-column order, so the number is the order sessions fill the slots. */}
        {draft.zones.map((z, i) => (
          <div key={`zone-${z.c}-${z.r}-${z.cs}-${z.rs}`} className="ed-zone" data-zone={i} style={{ gridArea: gridArea(z) }}>
            {i + 1}
            <button title="Remove slot" aria-label={`Remove slot ${i + 1}`} onPointerDown={(e) => e.stopPropagation()}
              onClick={() => setDraft((d) => removeZone(d, i))}>✕</button>
          </div>
        ))}
        {dividers("cols")}
        {dividers("rows")}
      </div>
      <div className="lay-foot">
        <span>Drag across cells to make a slot (it replaces any slot it overlaps). Drag a line to resize. Numbers are the order sessions fill the slots.</span>
        <span className="lay-sp" />
        <button className="btn" onClick={onCancel}>Cancel</button>
        <button className="btn btn-go" onClick={() => onSave(draft)}>Save and use</button>
      </div>
    </LayoutModal>
  );
}
