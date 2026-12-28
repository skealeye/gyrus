import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { grid, usableZones } from "../layout/layouts";
import { fillZones } from "../layout/fill";
import { empty, fit, fitZones, land, onField, place, type Placement, type Result } from "../layout/placement";
import { applyTrackFr } from "../layout/resize";
import { move } from "./motion";
import { projectKey } from "../tiles/names";
import { showToast } from "../ui/toastStore";
import { fieldState, layoutById, savedPinned, savedSlots, togglePin } from "./fieldState";
import { DEFAULT_LAYOUTS, readSaved, savedUnreadable, type SavedLayouts } from "./savedLayouts";

export type LayoutPrefs = Omit<SavedLayouts, "slots" | "pinned">;
export interface FieldTile { key: number; cwd: string }

const SAVE_DEBOUNCE_MS = 300;
const LOAD_RETRY_MS = 2000; // layouts.json unreadable: try again every 2 s …
const LOAD_RETRIES = 30; // … for a minute, then give up saving for this run rather than risk the file
export const REFUSED_MS = 4000; // long enough to read why a promotion was refused

const slotCountFor = (prefs: LayoutPrefs, w: number, h: number) => {
  const { fieldSize } = fieldState(w, h, prefs.sidelineOpen);
  return grid(layoutById(prefs.custom, prefs.active), fieldSize.w, fieldSize.h).zones.length;
};

/**
 * The field: layout prefs, the grid they give at this window size, and which session sits in which slot.
 * Loads layouts.json once the desktop api is ready and saves it (debounced) whenever something saved changes.
 * `noSeed`: sessions already seated elsewhere (restored ones), which a late layouts.json never moves to their folder's slot.
 */
export function useField(tiles: FieldTile[], win: { w: number; h: number }, protect: number | null = null, noSeed?: { readonly current: ReadonlySet<number> }) {
  const protectRef = useRef(protect); // the popped-out / full-screen tile: a shrinking field never bumps it
  protectRef.current = protect;
  const [prefs, setPrefs] = useState<LayoutPrefs>(() => {
    const { slots: _s, pinned: _p, ...rest } = DEFAULT_LAYOUTS;
    return rest;
  });
  const prefsRef = useRef(prefs);
  prefsRef.current = prefs;
  const { dock, fieldSize } = fieldState(win.w, win.h, prefs.sidelineOpen);
  const activeLayout = layoutById(prefs.custom, prefs.active);
  const g = applyTrackFr(grid(activeLayout, fieldSize.w, fieldSize.h), activeLayout.id, prefs.trackFr);
  const slotCount = g.zones.length;
  const slotCountRef = useRef(slotCount);
  slotCountRef.current = slotCount;
  // Zones under MIN_TILE_W x MIN_TILE_H: their sessions are minimized until the zone is big enough again (fitZones).
  // The first tile, if there is one yet (a restore adds its tiles later).
  const [placement, setPlacement] = useState<Placement>(() => (tiles.length ? land(empty(), tiles[0].key, slotCount, "auto").p : { ...empty(), slots: Array(slotCount).fill(null) }));
  const placementRef = useRef(placement);
  // With "fill empty slots" a taken slot is as big as the empty ones it grew over: that is the size it needs (so 2 sessions
  // in a 4-slot Side by side are two panes that can each be dragged to the minimum, not one pane 3 slots wide at least).
  // A slot grown over is not shown at all, so its own size never matters (and must not flip mid-drag: any change to the
  // too-small set is an animated move, which would cancel the pointer drag).
  const shown = prefs.fill ? fillZones(g, g.zones.map((_, i) => placement.slots[i] != null)) : g.zones;
  const usable = usableZones(g, fieldSize.w, fieldSize.h, shown.map((z, i) => z ?? g.zones[i])).map((u, i) => u || shown[i] === null);
  const usableRef = useRef(usable);
  usableRef.current = usable;
  const usableKey = usable.map((u) => (u ? 1 : 0)).join("");
  // Each folder's last slot and pins, loaded from layouts.json and kept current (see savedSlots / savedPinned).
  const saved = useRef<{ slots: Record<string, number>; pinned: string[] }>({ slots: {}, pinned: [] });
  const [loaded, setLoaded] = useState(false); // the saved state has arrived; only then is anything saved
  const [ready, setReady] = useState(false); // the first read is over (arrived, or unreadable for now): slots can be seated
  const tilesRef = useRef(tiles);
  tilesRef.current = tiles;

  /** Apply a placement change; a refusal (manual swap-out, all pinned) is a toast and changes nothing. */
  const commit = useCallback((r: Result): boolean => {
    if (r.refused) {
      showToast(r.refused, REFUSED_MS);
      return false;
    }
    if (r.p !== placementRef.current) {
      placementRef.current = r.p;
      setPlacement(r.p);
    }
    return true;
  }, []);

  // The slot count changed (window resize in a dynamic layout, a layout switch, the sideline toggled): fit, which
  // keeps the popped-out tile, pins and the focused session, remembers bumped sessions and brings them back first.
  // Then fitZones: sessions in zones too small for a tile are minimized, and come back when their zone is big enough.
  // A slot-count change (or one inside a running move, e.g. a layout switch) applies before paint, so no frame shows a
  // stale placement; a zone getting too small or big enough on a window resize is its own animated move.
  const settling = useRef(false);
  useLayoutEffect(() => {
    if (settling.current) return; // a move is about to apply it, with the sizes current then
    const settle = (p: Placement): Placement => {
      const keep = protectRef.current === null ? [] : [protectRef.current];
      const n = slotCountRef.current;
      // fit() already avoids the new grid's too-small slots when it moves sessions or brings bumped ones back.
      const tooSmall = usableRef.current.map((u, i) => (u ? -1 : i)).filter((i) => i >= 0);
      const fitted = p.slots.length !== n ? fit({ ...p, tooSmall }, n, keep).p : p;
      return fitZones(fitted, usableRef.current, keep).p;
    };
    const cur = placementRef.current;
    const next = settle(cur);
    if (next === cur) return;
    if (cur.slots.length !== slotCount || document.documentElement.dataset.moving !== undefined) {
      commit({ p: next });
      return;
    }
    settling.current = true;
    const shrink = cur.slots.filter((k): k is number => k != null && !onField(next, k));
    move(() => {
      settling.current = false;
      commit({ p: settle(placementRef.current) });
    }, { shrink });
  }, [slotCount, usableKey, placement, protect, commit]);

  useEffect(() => {
    let stop = false;
    const load = () => {
      const api = window.pywebview?.api;
      if (!api?.projects) return false;
      // The file exists but couldn't be read (or the bridge call failed): keep the defaults on screen, retry, and stay
      // unsaved until a real read succeeds, so a passing lock never writes defaults over the user's layouts.
      const retry = () => {
        if (stop) return;
        setReady(true);
        if (tries++ >= LOAD_RETRIES) return;
        retryTimer = setTimeout(() => api.layouts?.().then(apply, retry), LOAD_RETRY_MS);
      };
      const apply = (raw: unknown) => {
        if (stop) return;
        if (savedUnreadable(raw)) { retry(); return; }
        const st = readSaved(raw);
        const next: LayoutPrefs = { custom: st.custom, active: layoutById(st.custom, st.active).id, sidelineOpen: st.sidelineOpen, swapOut: st.swapOut, fill: st.fill, trackFr: st.trackFr };
        saved.current = { slots: st.slots, pinned: st.pinned };
        // Sessions opened before the state arrived (the first tile) go back to their folder's saved slot and pin.
        const count = slotCountFor(next, window.innerWidth, window.innerHeight);
        let p = placementRef.current;
        for (const t of tilesRef.current) {
          const f = projectKey(t.cwd);
          const s = st.slots[f];
          if (noSeed?.current.has(t.key)) continue;
          if (onField(p, t.key) && s !== undefined && s < count && p.slots[s] == null && !p.tooSmall.includes(s)) p = place(p, t.key, s).p;
          // Set, not toggle: a second run of this load (StrictMode) must not unpin.
          if (st.pinned.includes(f) && !p.pinned.has(t.key) && s !== undefined && p.slots[s] === t.key) p = togglePin(p, t.key);
        }
        commit({ p });
        setPrefs(next);
        setLoaded(true);
        setReady(true);
      };
      if (!api.layouts) setReady(true);
      api.layouts?.().then(apply, retry);
      return true;
    };
    let tries = 0;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    if (load()) return () => { stop = true; clearTimeout(retryTimer); };
    window.addEventListener("pywebviewready", load, { once: true });
    return () => { stop = true; clearTimeout(retryTimer); window.removeEventListener("pywebviewready", load); };
  }, [commit, noSeed]);

  // Keep each folder's saved slot and pin current, and save (debounced, and only when something saved changed).
  const lastSaved = useRef("");
  const pendingSave = useRef<SavedLayouts | null>(null);
  const flushSave = useCallback(() => {
    const state = pendingSave.current;
    if (!state) return;
    pendingSave.current = null;
    lastSaved.current = JSON.stringify(state);
    window.pywebview?.api?.save_layouts?.(state)?.catch(() => {});
  }, []);
  useEffect(() => {
    if (!loaded) return;
    saved.current = { slots: savedSlots(saved.current.slots, tiles, placement), pinned: savedPinned(saved.current.pinned, tiles, placement) };
    const state: SavedLayouts = { ...prefs, ...saved.current };
    if (JSON.stringify(state) === lastSaved.current) {
      pendingSave.current = null;
      return;
    }
    pendingSave.current = state;
    const id = setTimeout(flushSave, SAVE_DEBOUNCE_MS);
    return () => clearTimeout(id);
  }, [loaded, prefs, tiles, placement, flushSave]);
  // Closing the window inside the debounce must not lose the last change.
  useEffect(() => {
    window.addEventListener("beforeunload", flushSave);
    window.addEventListener("pagehide", flushSave);
    return () => {
      window.removeEventListener("beforeunload", flushSave);
      window.removeEventListener("pagehide", flushSave);
    };
  }, [flushSave]);

  return { prefs, setPrefs, prefsRef, dock, g, layoutId: activeLayout.id, usable, slotCountRef, placement, placementRef, commit, saved, ready };
}
