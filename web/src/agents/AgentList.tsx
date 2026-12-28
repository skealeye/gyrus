import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import type { AgentRow } from "../net/hubClient";
import { durationText, listRows, MAX_VISIBLE, type ShownRow } from "./model";
import { listClosed, listOpened } from "./openList";
import { useNow } from "../util/clock";
import "./agents.css";

export interface ListedRow { sid: string; row: AgentRow }

export type ListCloseReason = "escape" | "outside" | "row" | "replaced";

export interface AgentListProps {
  anchor: HTMLElement; // the chip (or the ⋯ button): the list drops under it, right-aligned
  title: string;
  rows: ListedRow[];
  sessions?: Record<string, { name: string; color: string }>; // the every-session list: each task starts with its session's name
  onRow?: (sid: string) => void;
  onClose: (reason: ListCloseReason) => void;
}

const WIDTH = 400;
const MARGIN = 8;
const ROW_H = 52; // .al-row's fixed height, so MAX_VISIBLE rows show before the list scrolls
const LEAVE_MS = 300;
const SEP = "\u0001"; // row keys are sid + SEP + row id: ids only need to be unique within a session
const keyed = (rows: ListedRow[]): AgentRow[] => rows.map(({ sid, row }) => ({ ...row, id: sid + SEP + row.id }));
const sidOf = (key: string) => key.slice(0, key.indexOf(SEP));
const reducedMotion = () => document.documentElement.dataset.motion === "reduced";

/** The agents working in one session or in every session. A portal over everything but the modals (z-index 72). */
export function AgentList({ anchor, title, rows, sessions, onRow, onClose }: AgentListProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);
  const now = useNow(); // durations tick only while a list is open
  // Updates change the text in place: rows keep their keys and places, and only leaving rows animate.
  const [src, setSrc] = useState(rows);
  const [shown, setShown] = useState<ShownRow[]>(() => listRows([], keyed(rows)));
  if (src !== rows) {
    setSrc(rows);
    setShown((s) => listRows(s, keyed(rows)));
  }
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    const close = () => closeRef.current("replaced");
    listOpened(close); // one list open app-wide: the other one closes
    return () => listClosed(close);
  }, []);

  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  useEffect(() => {
    const t = timers.current;
    for (const { row, leaving } of shown) {
      if (leaving && !t.has(row.id)) {
        t.set(row.id, setTimeout(() => {
          t.delete(row.id);
          setShown((s) => s.filter((x) => !(x.leaving && x.row.id === row.id)));
        }, reducedMotion() ? 0 : LEAVE_MS));
      } else if (!leaving && t.has(row.id)) { // back before its slide-out ended
        clearTimeout(t.get(row.id));
        t.delete(row.id);
      }
    }
  }, [shown]);
  useEffect(() => () => { for (const id of timers.current.values()) clearTimeout(id); }, []);

  useLayoutEffect(() => {
    const place = () => {
      const a = anchor.getBoundingClientRect();
      if (!a.width && !a.height) return; // the anchor is hidden for now: stay put
      const w = ref.current?.getBoundingClientRect().width ?? WIDTH;
      setPos({ top: a.bottom + 6, left: Math.max(MARGIN, Math.min(a.right - w, window.innerWidth - w - MARGIN)) });
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [anchor]);

  useEffect(() => {
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!ref.current?.contains(t) && !anchor.contains(t)) closeRef.current("outside"); // the chip toggles it itself
    };
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation(); // never reaches Claude
      closeRef.current("escape");
    };
    document.addEventListener("pointerdown", onDown, true);
    window.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("pointerdown", onDown, true);
      window.removeEventListener("keydown", onKey, true);
    };
  }, [anchor]);

  const pick = (sid: string) => {
    if (!onRow) return;
    onRow(sid);
    closeRef.current("row");
  };

  return createPortal(
    <div ref={ref} className="agent-list" role="dialog" aria-label={title} style={pos ?? { left: -9999, top: -9999 }}
      onContextMenu={(e) => e.preventDefault()}>
      <h3 className="al-title">{title}</h3>
      {shown.length === 0 && <div className="al-empty">No agents working.</div>}
      {shown.length > 0 && (
        <div className="al-rows" style={{ maxHeight: ROW_H * MAX_VISIBLE }}>
          {shown.map(({ row, leaving }) => {
            const sid = sidOf(row.id);
            const s = sessions?.[sid];
            const now_ = row.now || (row.kind === "agent" ? "Thinking…" : "");
            return (
              <div key={row.id} className="al-row" data-kind={row.kind} data-leaving={leaving ? "" : undefined}
                style={s ? { ["--sc" as string]: s.color } : undefined}
                {...(onRow && !leaving ? {
                  role: "button", tabIndex: 0, title: `Go to ${s?.name ?? "this session"}`, onClick: () => pick(sid),
                  onKeyDown: (e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(sid); } },
                } : {})}>
                <span className="al-dot" aria-hidden />
                <span className="al-what">
                  {s && <i className="al-session">{s.name}</i>}
                  {row.task}
                  <span className="al-kind">{row.type}</span>
                </span>
                <span className="al-time">{durationText(now - row.started)}</span>
                <span className="al-now">{now_}</span>
              </div>
            );
          })}
        </div>
      )}
    </div>,
    document.body,
  );
}
