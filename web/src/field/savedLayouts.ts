/** The layout state saved in %APPDATA%\Gyrus\layouts.json, through the desktop api (Task 2's LayoutStore). */
import { validLayout, type Layout } from "../layout/layouts";
import { readTrackFr, type TrackFr } from "../layout/resize";
import type { SwapOut } from "../layout/placement";

export type SavedLayouts = {
  custom: Layout[];
  active: string;
  sidelineOpen: boolean;
  swapOut: SwapOut;
  fill: boolean; // "Fill empty slots": taken slots grow over empty ones (display only, see layout/fill.ts)
  trackFr: TrackFr; // sizes the user dragged the dividers to, per layout and track count (layout/resize.ts)
  slots: Record<string, number>; // normcase(folder) -> slot index
  pinned: string[]; // normcase(folder)
};

/** The desktop-api methods for it (absent in a plain browser: then the defaults are used and nothing is saved). */
export interface LayoutsApi {
  layouts?: () => Promise<unknown>;
  save_layouts?: (state: SavedLayouts) => Promise<unknown>;
}

export const DEFAULT_LAYOUTS: SavedLayouts = { custom: [], active: "auto", sidelineOpen: true, swapOut: "auto", fill: true, trackFr: {}, slots: {}, pinned: [] };

/** What the backend returned, checked again: anything missing or malformed falls back to its default. */
/** The store couldn't read layouts.json right now (a lock or antivirus): retry, and never save defaults over it. */
export function savedUnreadable(raw: unknown): boolean {
  return typeof raw === "object" && raw !== null && (raw as Record<string, unknown>).unreadable === true;
}

export function readSaved(raw: unknown): SavedLayouts {
  const d = DEFAULT_LAYOUTS;
  if (typeof raw !== "object" || raw === null) return { ...d };
  const o = raw as Record<string, unknown>;
  const custom = Array.isArray(o.custom) ? o.custom.map(validLayout).filter((l): l is Layout => !!l) : [];
  const slots: Record<string, number> = {};
  if (typeof o.slots === "object" && o.slots !== null && !Array.isArray(o.slots)) {
    for (const [k, v] of Object.entries(o.slots)) if (Number.isInteger(v) && (v as number) >= 0) slots[k] = v as number;
  }
  return {
    custom,
    active: typeof o.active === "string" ? o.active : d.active,
    sidelineOpen: typeof o.sidelineOpen === "boolean" ? o.sidelineOpen : d.sidelineOpen,
    swapOut: o.swapOut === "manual" ? "manual" : "auto",
    fill: typeof o.fill === "boolean" ? o.fill : d.fill,
    trackFr: readTrackFr(o.trackFr),
    slots,
    pinned: Array.isArray(o.pinned) ? o.pinned.filter((x): x is string => typeof x === "string") : [],
  };
}
