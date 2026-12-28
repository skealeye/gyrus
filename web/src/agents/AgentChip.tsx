import { useLayoutEffect, useRef, type MouseEvent } from "react";
import { SpyIcon } from "./SpyIcon";
import { shouldBump } from "./model";
import "./agents.css";

export interface AgentChipProps {
  count: number;
  title: string;
  onClick: (e: MouseEvent<HTMLButtonElement>) => void;
  open?: boolean; // its list is open: it stays (as the list's anchor) even at 0
  hide?: boolean; // folded into the tile's ⋯ menu: kept mounted so the bump remembers the count
  place?: "tile" | "top";
}

/** The spy icon and how many agents are working. Hidden at 0 (unless its list is open); bumps when the number changes. */
export function AgentChip({ count, title, onClick, open, hide, place = "tile" }: AgentChipProps) {
  const ref = useRef<HTMLButtonElement>(null);
  const prev = useRef<number | null>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (el && shouldBump(prev.current, count)) {
      el.removeAttribute("data-bump");
      void el.offsetWidth; // restart the animation when the number changes again mid-bump
      el.setAttribute("data-bump", "");
    }
    prev.current = count;
  }, [count]);
  const hidden = !!hide || (count === 0 && !open);
  return (
    <button ref={ref} className="agent-chip" data-place={place} data-hb={place === "tile" ? "agents" : undefined} hidden={hidden}
      title={title} aria-label={`${title}: ${count}`} aria-haspopup="dialog" aria-expanded={!!open}
      onClick={onClick} onAnimationEnd={(e) => { if (e.target === e.currentTarget) e.currentTarget.removeAttribute("data-bump"); }}>
      <SpyIcon />
      <span className="agent-n">{count}</span>
      {count > 0 && <span className="agent-live" aria-hidden />}
    </button>
  );
}
