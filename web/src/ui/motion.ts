// Motion preference. Gyrus animates by default even when Windows "Animation effects" is off
// (WebView2 then reports prefers-reduced-motion). CSS keys off html[data-motion="reduced"].
export type MotionPref = "on" | "reduced" | "system";

export const MOTION_KEY = "gyrus.motion";
export const DEFAULT_MOTION: MotionPref = "on";

export function resolveMotion(pref: MotionPref, systemReduced: boolean): "on" | "reduced" {
  if (pref === "system") return systemReduced ? "reduced" : "on";
  return pref;
}

export function readMotionPref(storage: Pick<Storage, "getItem">): MotionPref {
  try {
    const v = storage.getItem(MOTION_KEY);
    return v === "on" || v === "reduced" || v === "system" ? v : DEFAULT_MOTION;
  } catch {
    return DEFAULT_MOTION;
  }
}

/** Sets html[data-motion] from a preference. */
export function applyMotionPref(pref: MotionPref): void {
  const systemReduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.documentElement.dataset.motion = resolveMotion(pref, systemReduced);
}

/** First paint: the preference cached in localStorage. The saved setting (Settings.motion) takes over once loaded and refreshes this cache. */
export function applyMotion(): void {
  applyMotionPref(readMotionPref(window.localStorage));
}

export function cacheMotion(pref: MotionPref, storage: Pick<Storage, "setItem"> = window.localStorage): void {
  try {
    storage.setItem(MOTION_KEY, pref);
  } catch {
    // storage unavailable: the next launch starts from the default
  }
}
