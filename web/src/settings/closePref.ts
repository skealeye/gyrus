import type { CloseChoice } from "../persist/restore";

/** Settings changed the "when closing" choice: App updates the one it holds for this run. */
export const CLOSE_PREF_EVENT = "gyrus:close-pref";

export const CLOSE_PREF_CHOICES: { value: CloseChoice; label: string }[] = [
  { value: "ask", label: "Ask" }, { value: "keep", label: "Keep sessions for next time" }, { value: "close", label: "Close all sessions" },
];

export function announceClosePref(choice: CloseChoice): void {
  window.dispatchEvent(new CustomEvent<CloseChoice>(CLOSE_PREF_EVENT, { detail: choice }));
}
