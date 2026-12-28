import type { KeyLike } from "./shortcuts";

/** xterm sends a plain "\r" for Ctrl+Enter, the same as Enter, which submits. ESC+CR (Alt+Enter) is a newline in Claude's prompt. */
export const NEWLINE_SEQUENCE = "\x1b\r";

/** True for a Ctrl+Enter key press that should insert a newline (not Ctrl+J: Gyrus uses that for "next waiting"). */
export const isCtrlEnter = (e: KeyLike & { type?: string }): boolean =>
  (e.type === undefined || e.type === "keydown") && e.key === "Enter" && e.ctrlKey && !e.shiftKey && !e.altKey && !e.metaKey;
