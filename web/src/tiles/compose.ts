const PASTE_START = "\x1b[200~";
const PASTE_END = "\x1b[201~";

/**
 * Text typed in the M box -> what to write to the pty. The body goes first (bracketed paste when it has newlines,
 * so they are not taken as Enter); Enter is a SEPARATE later write, because Claude Code treats a multi-character
 * burst ending in "\r" as a paste and would insert a newline instead of submitting. Blank text sends nothing.
 */
export function composeSend(text: string): { body: string; submit: "\r" } | null {
  if (!text.trim()) return null;
  const t = text.replace(/\r?\n/g, "\n");
  return { body: t.includes("\n") ? PASTE_START + t + PASTE_END : t, submit: "\r" };
}

/** Delay before the separate Enter write. */
export const SUBMIT_DELAY_MS = 40;

/** Send typed text the way the M box does: body now, Enter SUBMIT_DELAY_MS later. False when nothing was sent. */
export function submitText(text: string, write: (data: string) => boolean): boolean {
  const c = composeSend(text);
  if (!c || !write(c.body)) return false;
  setTimeout(() => write(c.submit), SUBMIT_DELAY_MS);
  return true;
}
