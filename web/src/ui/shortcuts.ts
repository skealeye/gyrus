/** Gyrus's keyboard shortcuts, in one table: App's key handler (through matchShortcut) and Settings' list both read it. */

export type Action = "sideline" | "gallery" | { layout: number } | "nextWaiting" | "newSession" | "closeView" | "catchUp" | "catchUpHistory" | "settings";
export type KeyLike = { key: string; ctrlKey: boolean; shiftKey: boolean; altKey: boolean; metaKey: boolean };

export type Shortcut = {
  id: string;
  /** As shown in the list. */
  keys: string;
  description: string;
  /** The action this key press means, else null. */
  match: (e: KeyLike) => Action | null;
  /** Key presses that must match, with the action each gives (checked by the tests). */
  samples: [KeyLike, Action][];
};

const key = (k: string, m: { ctrl?: boolean; shift?: boolean; alt?: boolean } = {}): KeyLike =>
  ({ key: k, ctrlKey: !!m.ctrl, shiftKey: !!m.shift, altKey: !!m.alt, metaKey: false });
const lower = (e: KeyLike) => (e.key.length === 1 ? e.key.toLowerCase() : e.key);
const bare = (e: KeyLike) => !e.metaKey;

// Ctrl+Shift+K/H, not Ctrl+K/H: those are Claude's delete-to-end-of-line and backspace.
const ctrlShift = (k: string, action: Action) => (e: KeyLike): Action | null =>
  bare(e) && e.ctrlKey && e.shiftKey && !e.altKey && lower(e) === k ? action : null;
const ctrlOnly = (k: string, action: Action) => (e: KeyLike): Action | null =>
  bare(e) && e.ctrlKey && !e.shiftKey && !e.altKey && lower(e) === k ? action : null;

export const SHORTCUTS: Shortcut[] = [
  { id: "catchUp", keys: "Ctrl+Shift+K", description: "Catch up: what each session did while you were away", match: ctrlShift("k", "catchUp"),
    samples: [[key("K", { ctrl: true, shift: true }), "catchUp"], [key("k", { ctrl: true, shift: true }), "catchUp"]] },
  { id: "catchUpHistory", keys: "Ctrl+Shift+H", description: "Catch up history for the focused session", match: ctrlShift("h", "catchUpHistory"),
    samples: [[key("H", { ctrl: true, shift: true }), "catchUpHistory"]] },
  { id: "nextWaiting", keys: "Ctrl+J", description: "Jump to the next session waiting for you", match: ctrlOnly("j", "nextWaiting"),
    samples: [[key("j", { ctrl: true }), "nextWaiting"], [key("J", { ctrl: true }), "nextWaiting"]] },
  { id: "newSession", keys: "Ctrl+N", description: "New session", match: ctrlOnly("n", "newSession"), samples: [[key("n", { ctrl: true }), "newSession"]] },
  { id: "sideline", keys: "Ctrl+Shift+B", description: "Show or hide the minimized sessions", match: ctrlShift("b", "sideline"),
    samples: [[key("B", { ctrl: true, shift: true }), "sideline"]] },
  { id: "gallery", keys: "Ctrl+Shift+L", description: "Open the layout gallery", match: ctrlShift("l", "gallery"),
    samples: [[key("L", { ctrl: true, shift: true }), "gallery"]] },
  { id: "layout", keys: "Ctrl+Alt+1–9", description: "Switch to layout 1–9",
    // By key, not code: AltGr arrives as Ctrl+Alt, and a character typed with it must still reach the terminal.
    match: (e) => (bare(e) && e.ctrlKey && e.altKey && !e.shiftKey && /^[1-9]$/.test(e.key) ? { layout: Number(e.key) } : null),
    samples: [1, 5, 9].map((n): [KeyLike, Action] => [key(String(n), { ctrl: true, alt: true }), { layout: n }]) },
  { id: "settings", keys: "Ctrl+,", description: "Open or close Settings", match: ctrlOnly(",", "settings"), samples: [[key(",", { ctrl: true }), "settings"]] },
  { id: "closeView", keys: "Shift+Esc", description: "Put a popped-out session back", match: (e) =>
      (bare(e) && !e.ctrlKey && e.shiftKey && !e.altKey && e.key === "Escape" ? "closeView" : null),
    samples: [[key("Escape", { shift: true }), "closeView"]] },
];

/** Handled inside a terminal (TerminalPane), listed here so Settings shows them. */
export const TERMINAL_SHORTCUTS: { id: string; keys: string; description: string }[] = [
  { id: "zoomWheel", keys: "Ctrl+scroll", description: "Zoom the text in one session" },
  { id: "zoomReset", keys: "Ctrl+0", description: "Reset that session's zoom" },
];

export const SHORTCUTS_NOTE = "Every other key goes to Claude.";

export function matchShortcut(e: KeyLike): Action | null {
  for (const s of SHORTCUTS) {
    const a = s.match(e);
    if (a) return a;
  }
  return null;
}
