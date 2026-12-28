import { createElement, use, type ComponentType, type ReactElement } from "react";

/**
 * The big overlays load on demand, each in its own chunk, so the first paint does not wait for code it may never use.
 * Each is preloaded in the background shortly after startup (and when its button is hovered or focused), so by the
 * time anyone opens one it is already here and renders at once. An open that beats the preload suspends (the parent's
 * <Suspense fallback={null}>) and shows the overlay as soon as the code arrives.
 * Chunk paths are relative to index.html (vite `base: './'`), so they resolve in the pywebview window's local server.
 *
 * Not React.lazy: that suspends on its first render even when the module is already loaded, and React holds a revealed
 * Suspense boundary back for 300 ms. Here a loaded overlay renders synchronously.
 */
function overlay<P extends object>(load: () => Promise<ComponentType<P>>) {
  let Loaded: ComponentType<P> | null = null;
  let loading: Promise<void> | null = null;
  const start = (): Promise<void> => (loading ??= load().then(
    (c) => { Loaded = c; },
    (e) => { loading = null; throw e; }, // a failed load is tried again on the next open
  ));
  const Overlay = (props: P): ReactElement => {
    if (!Loaded) use(start());
    return createElement(Loaded!, props);
  };
  return { Overlay, start };
}

const overlays = {
  settings: overlay(() => import("./settings/SettingsPage").then((m) => m.SettingsPage)),
  catchUp: overlay(() => import("./catchup/CatchUp").then((m) => m.CatchUp)),
  gallery: overlay(() => import("./layout/Gallery").then((m) => m.Gallery)),
  editor: overlay(() => import("./layout/Editor").then((m) => m.Editor)),
  picker: overlay(() => import("./picker/FolderPicker").then((m) => m.FolderPicker)),
};
export type OverlayName = keyof typeof overlays;

export const SettingsPage = overlays.settings.Overlay;
export const CatchUp = overlays.catchUp.Overlay;
export const Gallery = overlays.gallery.Overlay;
export const Editor = overlays.editor.Overlay;
export const FolderPicker = overlays.picker.Overlay;

/** Start loading one overlay's code (a no-op once it is loaded; a failed load just means it loads again when opened). */
export const preload = (name: OverlayName): void => { overlays[name].start().catch(() => {}); };

const ORDER: OverlayName[] = ["settings", "catchUp", "gallery", "picker", "editor"];
const START_DELAY_MS = 400; // let the first terminals appear first
const IDLE_TIMEOUT_MS = 1500;

type Idle = (cb: () => void, opts?: { timeout: number }) => unknown;
const whenIdle: Idle = (cb, opts) => {
  const ric = (window as unknown as { requestIdleCallback?: Idle }).requestIdleCallback;
  return ric ? ric(cb, opts) : setTimeout(cb, 50);
};

/** After startup, preload every overlay, one per idle slice so none of them costs a long task. */
export function preloadWhenIdle(): void {
  let i = 0;
  const next = () => {
    if (i >= ORDER.length) return;
    preload(ORDER[i++]);
    whenIdle(next, { timeout: IDLE_TIMEOUT_MS });
  };
  setTimeout(() => whenIdle(next, { timeout: IDLE_TIMEOUT_MS }), START_DELAY_MS);
}
