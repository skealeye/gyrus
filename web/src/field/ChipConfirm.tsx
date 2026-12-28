import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import "../tiles/TileMenu.css";

const MARGIN = 6;

/**
 * An in-app confirm at a point, for a sideline tab whose session is busy (the tile's own confirm bar is hidden with
 * it). Esc, a click outside or Cancel dismisses it; the confirm button has the keyboard.
 */
export function ChipConfirm({ x, y, text, action, onConfirm, onCancel }: {
  x: number; y: number; text: string; action: string; onConfirm: () => void; onCancel: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);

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
    ref.current?.querySelector<HTMLElement>(".btn-danger")?.focus();
    const onDown = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) onCancel(); };
    const onBlur = () => onCancel();
    document.addEventListener("pointerdown", onDown, true);
    window.addEventListener("blur", onBlur);
    return () => {
      document.removeEventListener("pointerdown", onDown, true);
      window.removeEventListener("blur", onBlur);
    };
  }, [onCancel]);

  return createPortal(
    <div ref={ref} className="tile-menu chip-confirm" role="alertdialog" aria-label={text} style={pos ?? { left: -9999, top: -9999 }}
      onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); onCancel(); } }}
      onContextMenu={(e) => e.preventDefault()}>
      <span className="chip-confirm-text">{text}</span>
      <div className="chip-confirm-actions">
        <button className="btn" onClick={onCancel}>Cancel</button>
        <button className="btn btn-danger" onClick={onConfirm}>{action}</button>
      </div>
    </div>,
    document.body,
  );
}
