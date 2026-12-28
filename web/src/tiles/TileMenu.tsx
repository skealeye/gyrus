import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { SWATCHES } from "./tileModel";
import "./TileMenu.css";

export interface TileMenuProps {
  x: number;
  y: number;
  color: string;
  onRename: () => void;
  onColor: (color: string) => void;
  onOpenFolder: () => void;
  onCloseSession: () => void;
  onDismiss: (reason: "escape" | "outside") => void;
}

const ROWS = 4; // rename, colour, open folder, close session
const MARGIN = 6;

/** Right-click menu for a tile header. Rendered in a portal so the tile's overflow/transform can't clip or offset it. */
export function TileMenu({ x, y, color, onRename, onColor, onOpenFolder, onCloseSession, onDismiss }: TileMenuProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ left: x, top: y });
  const [row, setRow] = useState(0);
  const [col, setCol] = useState(() => Math.max(0, SWATCHES.indexOf(color)));

  // Keep the whole menu inside the window.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const { width, height } = el.getBoundingClientRect();
    setPos({
      left: Math.max(MARGIN, Math.min(x, window.innerWidth - width - MARGIN)),
      top: Math.max(MARGIN, Math.min(y, window.innerHeight - height - MARGIN)),
    });
  }, [x, y]);

  useEffect(() => {
    const onDown = (e: PointerEvent) => {
      if (!ref.current?.contains(e.target as Node)) onDismiss("outside");
    };
    document.addEventListener("pointerdown", onDown, true);
    const onBlur = () => onDismiss("outside");
    window.addEventListener("blur", onBlur);
    return () => {
      document.removeEventListener("pointerdown", onDown, true);
      window.removeEventListener("blur", onBlur);
    };
  }, [onDismiss]);

  // Roving focus: exactly one control is focused at a time.
  useEffect(() => {
    const sel = row === 1 ? `[data-swatch="${col}"]` : `[data-row="${row}"]`;
    ref.current?.querySelector<HTMLElement>(sel)?.focus();
  }, [row, col]);

  const activate = (r: number) => {
    if (r === 0) onRename();
    else if (r === 1) onColor(SWATCHES[col]);
    else if (r === 2) onOpenFolder();
    else onCloseSession();
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    const stop = () => { e.preventDefault(); e.stopPropagation(); };
    if (e.key === "Escape") { stop(); onDismiss("escape"); }
    else if (e.key === "ArrowDown") { stop(); setRow((r) => (r + 1) % ROWS); }
    else if (e.key === "ArrowUp") { stop(); setRow((r) => (r + ROWS - 1) % ROWS); }
    else if (e.key === "ArrowRight" && row === 1) { stop(); setCol((c) => (c + 1) % SWATCHES.length); }
    else if (e.key === "ArrowLeft" && row === 1) { stop(); setCol((c) => (c + SWATCHES.length - 1) % SWATCHES.length); }
    else if (e.key === "Enter" || e.key === " ") { stop(); activate(row); }
    else if (e.key === "Tab") stop();
  };

  return createPortal(
    <div ref={ref} className="tile-menu" role="menu" aria-label="Tile menu" style={pos} onKeyDown={onKeyDown}
      onContextMenu={(e) => e.preventDefault()}>
      <button className="tm-item" role="menuitem" data-row={0} tabIndex={row === 0 ? 0 : -1}
        onMouseEnter={() => setRow(0)} onClick={() => activate(0)}>
        <span className="tm-ico" aria-hidden>✎</span> Rename…
      </button>
      <div className="tm-item tm-colors" role="group" aria-label="Project color" onMouseEnter={() => setRow(1)}>
        <span>Project color</span>
        <span className="tm-sws">
          {SWATCHES.map((c, i) => (
            <button key={c} className="tm-sw" data-swatch={i} role="menuitemradio" aria-checked={c === color}
              aria-label={c} tabIndex={row === 1 && col === i ? 0 : -1} data-current={c === color ? "" : undefined}
              style={{ background: c }} onClick={() => onColor(c)} />
          ))}
        </span>
      </div>
      <button className="tm-item" role="menuitem" data-row={2} tabIndex={row === 2 ? 0 : -1}
        onMouseEnter={() => setRow(2)} onClick={() => activate(2)}>
        <span className="tm-ico" aria-hidden>📂</span> Open folder
      </button>
      <button className="tm-item tm-danger" role="menuitem" data-row={3} tabIndex={row === 3 ? 0 : -1}
        onMouseEnter={() => setRow(3)} onClick={() => activate(3)}>
        <span className="tm-ico" aria-hidden>✕</span> Close session
      </button>
    </div>,
    document.body,
  );
}
