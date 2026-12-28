export type TileView = "grid" | "popout" | "fullscreen";
export type ViewAction = "popout" | "fullscreen" | "close";
/** A field tile shows its terminal or its Conversation (the old M view); either way the terminal stays mounted. */
export type TileMode = "terminal" | "conversation";

/** One tile's view after an action. */
export function nextView(_current: TileView, action: ViewAction): TileView {
  return action === "close" ? "grid" : action;
}

/** The single tile that is out of the grid, if any. */
export type OutState = { key: number; view: Exclude<TileView, "grid"> } | null;

/** Apply an action to a tile: at most one tile is out at a time, so opening another returns the first to the grid. */
export function openView(state: OutState, key: number, action: ViewAction): OutState {
  const v = nextView(viewOf(state, key), action);
  return v === "grid" ? (state?.key === key ? null : state) : { key, view: v };
}

export function viewOf(state: OutState, key: number): TileView {
  return state && state.key === key ? state.view : "grid";
}

/** Whether the terminal is shown: always in pop-out/full screen, else in Terminal mode. */
export function terminalVisible(mode: TileMode, view: TileView): boolean {
  return view !== "grid" || mode === "terminal";
}

/** After a view change only the tile that is still the focused one takes the keyboard; a jump elsewhere owns focus. */
export function shouldRefocusOnViewChange(isFocusedTile: boolean, prev: TileView, view: TileView): boolean {
  return isFocusedTile && prev !== view;
}
