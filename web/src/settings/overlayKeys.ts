/**
 * What Esc does while the Settings page or the theme popover is open. It is listened for on the window (so it works
 * after the focused element was removed, e.g. a name prompt closing), in the bubble phase so an inner control that
 * handles its own Esc (a name prompt, an open dropdown) calls preventDefault and wins.
 */
export function overlayEscape(e: { key: string; defaultPrevented: boolean }, previewing: string | null): "none" | "restore" | "close" {
  if (e.key !== "Escape" || e.defaultPrevented) return "none";
  return previewing !== null ? "restore" : "close";
}

/** Calls `save` with the latest pushed value at most once per `ms`; `flush()` saves anything pending now. */
export function throttleTrailing<T>(save: (v: T) => void, ms: number) {
  let timer: ReturnType<typeof setTimeout> | null = null;
  let pending: { v: T } | null = null;
  const flush = () => {
    if (timer) clearTimeout(timer);
    timer = null;
    if (!pending) return;
    const { v } = pending;
    pending = null;
    save(v);
  };
  return {
    push(v: T) {
      pending = { v };
      if (!timer) timer = setTimeout(flush, ms);
    },
    flush,
  };
}
