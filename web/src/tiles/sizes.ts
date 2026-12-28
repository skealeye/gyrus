export const MIN_PTY_COLS = 20;
export const MIN_PTY_ROWS = 5;

// A hidden (sideline, Conversation view) or collapsed terminal reports ~0 size; fitting then would resize the pty to nonsense.
export function shouldFit(width: number, height: number): boolean {
  return width >= 50 && height >= 50;
}

// The pty size to send after a fit, or null when the terminal is hidden, too small to be real, or already that size
// (`last`, the size sent before): a same-size resize still makes Claude redraw its whole screen.
export function ptyResizeToSend(width: number, height: number, cols: number, rows: number,
  last?: { cols: number; rows: number } | null): { cols: number; rows: number } | null {
  if (!shouldFit(width, height) || cols < MIN_PTY_COLS || rows < MIN_PTY_ROWS) return null;
  return last && last.cols === cols && last.rows === rows ? null : { cols, rows };
}
