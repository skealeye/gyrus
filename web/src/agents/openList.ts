// Only one agents list is open app-wide: opening one closes the other. App reads anyListOpen() so its Esc
// handling leaves the list's Esc alone, and closes the open list when an overlay (Catch up) covers it.

let current: (() => void) | null = null;

/** A list opened; `close` asks its owner to close it. The list open before it is closed now. */
export function listOpened(close: () => void): void {
  const prev = current;
  current = close;
  if (prev && prev !== close) prev();
}

/** A list closed (unmounted). A list that was already replaced changes nothing. */
export function listClosed(close: () => void): void {
  if (current === close) current = null;
}

export const anyListOpen = (): boolean => current !== null;

export function closeAnyList(): void {
  const c = current;
  current = null;
  c?.();
}
