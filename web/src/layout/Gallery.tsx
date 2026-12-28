import { useEffect, useRef, type ReactNode } from "react";
import type { SwapOut } from "./placement";
import { isDynamic, type AnyLayout, type Layout } from "./layouts";
import { gridArea } from "../field/fieldState";
import { cardSub, isCustom, previewGrid } from "./galleryModel";
import "./layout.css";

/**
 * The modal shell shared by the gallery and the editor. It takes the keyboard while open: Esc closes it and never
 * reaches the terminal behind it; a click on the backdrop closes it too.
 */
export function LayoutModal({ label, onClose, children }: { label: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  useEffect(() => { closeRef.current = onClose; });
  useEffect(() => {
    // Take focus away from the terminal, so keys typed while the modal is open land here.
    if (!ref.current?.contains(document.activeElement)) ref.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      closeRef.current();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);
  return (
    <div className="lay-back" onPointerDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={ref} className="lay-modal" role="dialog" aria-modal="true" aria-label={label} tabIndex={-1}>
        {children}
      </div>
    </div>
  );
}

export function Preview({ layout }: { layout: AnyLayout }) {
  const g = previewGrid(layout);
  return (
    <div className="lay-preview" data-dynamic={isDynamic(layout) ? layout.dynamic : undefined} aria-hidden
      style={{ gridTemplateColumns: g.cols.map((f) => `${f}fr`).join(" "), gridTemplateRows: g.rows.map((f) => `${f}fr`).join(" ") }}>
      {g.zones.map((z, i) => <div key={i} style={{ gridArea: gridArea(z) }} />)}
    </div>
  );
}

interface GalleryProps {
  layouts: AnyLayout[]; // gallery order
  active: string;
  swapOut: SwapOut;
  fill: boolean;
  onUse: (id: string) => void;
  onEdit: (layout: Layout) => void; // a custom layout, or a built-in to copy
  onNew: () => void;
  onDelete: (id: string) => void;
  onSwapOut: (s: SwapOut) => void;
  onFill: (on: boolean) => void;
  onClose: () => void;
}

/** A card per layout with a mini preview, the active one highlighted. ✎ edits (a copy of a built-in), 🗑 deletes a custom one. */
export function Gallery({ layouts, active, swapOut, fill, onUse, onEdit, onNew, onDelete, onSwapOut, onFill, onClose }: GalleryProps) {
  const activeRef = useRef<HTMLDivElement>(null);
  useEffect(() => { activeRef.current?.focus(); }, []);
  return (
    <LayoutModal label="Layouts" onClose={onClose}>
      <h2>Layouts <span className="lay-sp" /><button className="btn btn-go" onClick={onNew}>+ New layout</button></h2>
      <div className="lay-cards">
        {layouts.map((l, i) => (
          <div key={l.id} ref={l.id === active ? activeRef : undefined} className="lay-card" role="button" tabIndex={0} data-layout-id={l.id}
            data-active={l.id === active ? "" : undefined} aria-pressed={l.id === active} onClick={() => onUse(l.id)}
            onKeyDown={(e) => {
              if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
              e.preventDefault();
              onUse(l.id);
            }}>
            <div className="lay-card-head">
              <span title={l.name}>{l.name}</span>
              <span className="lay-sp" />
              {!isDynamic(l) && (
                <button className="lay-ic" data-act="edit" title={isCustom(l) ? "Edit" : "Edit a copy"} aria-label={isCustom(l) ? `Edit ${l.name}` : `Edit a copy of ${l.name}`}
                  onClick={(e) => { e.stopPropagation(); onEdit(l); }}>✎</button>
              )}
              {isCustom(l) && (
                <button className="lay-ic" data-act="delete" title="Delete" aria-label={`Delete ${l.name}`}
                  onClick={(e) => { e.stopPropagation(); onDelete(l.id); }}>🗑</button>
              )}
            </div>
            <Preview layout={l} />
            <div className="lay-card-sub">{cardSub(l, i)}</div>
          </div>
        ))}
      </div>
      <div className="lay-foot">
        <span title="Auto: opening a session when every slot is taken minimizes the one used longest ago. Manual: sessions stay until you minimize them.">Swap out</span>
        <span className="lay-swap" role="group" aria-label="Swap out">
          <button aria-pressed={swapOut === "auto"} onClick={() => onSwapOut("auto")}>Auto</button>
          <button aria-pressed={swapOut === "manual"} onClick={() => onSwapOut("manual")}>Manual</button>
        </span>
        <span title="On: sessions stretch over empty slots beside them, so no empty slot shows. Dragging a session shows every slot again.">Fill empty slots</span>
        <span className="lay-swap" role="group" aria-label="Fill empty slots">
          <button aria-pressed={fill} onClick={() => onFill(true)}>On</button>
          <button aria-pressed={!fill} onClick={() => onFill(false)}>Off</button>
        </span>
        <span className="lay-sp" />
        <span>Ctrl+Shift+L opens this · Esc closes</span>
      </div>
    </LayoutModal>
  );
}
