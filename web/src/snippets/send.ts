import type { SessionStatus } from "../net/hubClient";
import { SUBMIT_DELAY_MS } from "../tiles/compose";
import { canSend, snippetPayload, type Snippet } from "./model";
import { screenShowsChoice } from "./screen";

/** What decides, at click time and again just before Enter, whether a snippet may be written. */
export type SendGuard = {
  status: { current: SessionStatus | null };
  live: { current: boolean };
  screen: () => string[]; // the terminal's visible rows
};

/** "blocked": refused, nothing written. "none": nothing to write or the write failed. "typed": the body went out. */
export type SendResult = { result: "blocked" | "none" | "typed"; cancel: () => void };

/** True when a snippet may be written now: the latest status allows it and the screen shows no choice menu. */
export const guardAllows = (g: SendGuard): boolean => canSend(g.status.current, g.live.current) && !screenShowsChoice(g.screen());

/**
 * Writes a snippet the way the M box does: body now, then (Send mode) Enter as a separate write SUBMIT_DELAY_MS later.
 * The guard is read at click time, so a prompt that arrived after the list rendered blocks it, and read again just
 * before Enter: if a prompt appeared in between, the Enter is skipped (the typed text stays) and onSettled gets
 * "blocked". onSettled("sent") once everything went out. cancel() (unmount) drops a pending Enter and its callback.
 */
export function sendSnippet(
  s: Snippet, guard: SendGuard, write: (data: string) => boolean, onSettled?: (outcome: "sent" | "blocked") => void,
): SendResult {
  const noop = () => {};
  if (!guardAllows(guard)) return { result: "blocked", cancel: noop };
  const { body, submit } = snippetPayload(s);
  if (!body || !write(body)) return { result: "none", cancel: noop };
  if (!submit) {
    onSettled?.("sent");
    return { result: "typed", cancel: noop };
  }
  const timer = setTimeout(() => {
    if (!guardAllows(guard)) { onSettled?.("blocked"); return; }
    write(submit);
    onSettled?.("sent");
  }, SUBMIT_DELAY_MS);
  return { result: "typed", cancel: () => clearTimeout(timer) };
}
