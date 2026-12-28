/** Whether closing a tile menu / rename input should hand focus back to the tile's terminal. */
export function shouldRestoreFocus(reason: "escape" | "action" | "outside", active: "body" | "menu" | "other"): boolean {
  if (reason === "outside") return false; // the user clicked elsewhere; that click owns focus
  return active !== "other"; // something else (e.g. another tile's menu) has taken focus since
}

/** Where keyboard focus goes inside a tile: the terminal when shown, else the Conversation input box. */
export function focusSelector(termShown: boolean): string {
  return termShown ? ".xterm-helper-textarea" : ".convo-input textarea";
}

/** Focus the right element of the tile with this session id, according to its current view: terminal or Conversation (read from the DOM). */
export function focusTileBySid(sid: string | null | undefined): void {
  if (!sid) return;
  const tile = document.querySelector<HTMLElement>(`[data-sid="${sid}"]`);
  if (!tile) return;
  tile.querySelector<HTMLElement>(focusSelector(tile.dataset.term === "shown"))?.focus();
}
