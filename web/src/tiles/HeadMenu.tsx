import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import "./TileMenu.css";

export interface HeadMenuItem {
  id: string;
  icon: ReactNode;
  label: string;
  role?: "menuitem" | "menuitemcheckbox" | "menuitemradio";
  checked?: boolean;
  disabled?: boolean;
  divider?: boolean; // a line above it (it starts a new group)
  onSelect: () => void;
}

export interface HeadMenuProps {
  /** The ⋯ button (the menu opens under it, right-aligned), or a point (a click: the menu opens there, and a scroll closes it). */
  anchor: HTMLElement | { x: number; y: number };
  items: HeadMenuItem[];
  label?: string;
  onDismiss: (reason: "escape" | "outside" | "tab") => void;
}

const MARGIN = 6;

/** The tile header's ⋯ menu: the buttons a narrow header has no room for; also a terminal link's menu, at the click.
 * A portal, like TileMenu (z-index 70). */
export function HeadMenu({ anchor, items, label = "More tile buttons", onDismiss }: HeadMenuProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);
  const enabled = items.map((it, i) => (it.disabled ? -1 : i)).filter((i) => i >= 0);
  const [row, setRow] = useState(enabled[0] ?? 0);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const { width, height } = el.getBoundingClientRect();
    if (!(anchor instanceof HTMLElement)) {
      setPos({
        left: Math.max(MARGIN, Math.min(anchor.x, window.innerWidth - width - MARGIN)),
        top: Math.max(MARGIN, Math.min(anchor.y, window.innerHeight - height - MARGIN)),
      });
      return;
    }
    const a = anchor.getBoundingClientRect();
    const below = a.bottom + 4;
    setPos({
      left: Math.max(MARGIN, Math.min(a.right - width, window.innerWidth - width - MARGIN)),
      top: below + height + MARGIN <= window.innerHeight ? below : Math.max(MARGIN, a.top - 4 - height),
    });
  }, [anchor]);

  useEffect(() => {
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node;
      const onAnchor = anchor instanceof HTMLElement && anchor.contains(t); // the ⋯ button toggles it itself
      if (!ref.current?.contains(t) && !onAnchor) onDismiss("outside");
    };
    const onBlur = () => onDismiss("outside");
    // A menu at a point would be left beside what it was opened on once that scrolls away.
    const atPoint = !(anchor instanceof HTMLElement);
    const onScroll = (e: Event) => { if (!ref.current?.contains(e.target as Node)) onDismiss("outside"); };
    document.addEventListener("pointerdown", onDown, true);
    window.addEventListener("blur", onBlur);
    if (atPoint) {
      document.addEventListener("scroll", onScroll, true);
      document.addEventListener("wheel", onScroll, { capture: true, passive: true });
      window.addEventListener("resize", onBlur);
    }
    return () => {
      document.removeEventListener("pointerdown", onDown, true);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("scroll", onScroll, true);
      document.removeEventListener("wheel", onScroll, { capture: true });
      window.removeEventListener("resize", onBlur);
    };
  }, [anchor, onDismiss]);

  useEffect(() => {
    ref.current?.querySelector<HTMLElement>(`[data-row="${row}"]`)?.focus();
  }, [row, pos]);

  const step = (d: number) => {
    if (!enabled.length) return;
    const at = enabled.indexOf(row);
    setRow(enabled[(at + d + enabled.length) % enabled.length]);
  };
  const onKeyDown = (e: React.KeyboardEvent) => {
    const stop = () => { e.preventDefault(); e.stopPropagation(); };
    if (e.key === "Escape") { stop(); onDismiss("escape"); }
    else if (e.key === "ArrowDown") { stop(); step(1); }
    else if (e.key === "ArrowUp") { stop(); step(-1); }
    else if (e.key === "Home") { stop(); setRow(enabled[0] ?? 0); }
    else if (e.key === "End") { stop(); setRow(enabled[enabled.length - 1] ?? 0); }
    else if (e.key === "Tab") { stop(); onDismiss("tab"); }
    else if (e.key === "Enter" || e.key === " ") e.stopPropagation(); // the focused button clicks itself
  };

  return createPortal(
    <div ref={ref} className="tile-menu head-menu" role="menu" aria-label={label} onKeyDown={onKeyDown}
      style={pos ?? { left: -9999, top: -9999 }} onContextMenu={(e) => e.preventDefault()}>
      {items.map((it, i) => [
        it.divider ? <div key={`${it.id}-sep`} className="tm-sep" role="separator" /> : null,
        <button key={it.id} className="tm-item" role={it.role ?? "menuitem"} data-row={i} data-item={it.id} tabIndex={row === i ? 0 : -1}
          aria-checked={it.role && it.role !== "menuitem" ? !!it.checked : undefined} disabled={it.disabled}
          onMouseEnter={() => !it.disabled && setRow(i)} onClick={it.onSelect}>
          <span className="tm-ico" aria-hidden>{it.icon}</span> {it.label}
          {it.checked && <span className="tm-check" aria-hidden>✓</span>}
        </button>,
      ])}
    </div>,
    document.body,
  );
}
