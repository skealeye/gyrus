import { useEffect } from "react";
import { noteStays } from "./restore";
import "./persist.css";

export const RESTORE_NOTE_MS = 8000;

/** The bottom-right message after a restore: OK, and Ask me again on close when a close choice is
 * remembered (then it stays until dismissed). */
export function RestoreNote({ text, askAgain, onAskAgain, onClose }: { text: string; askAgain: boolean; onAskAgain: () => void; onClose: () => void }) {
  const stays = noteStays({ askAgain });
  useEffect(() => {
    if (stays) return;
    const id = setTimeout(onClose, RESTORE_NOTE_MS);
    return () => clearTimeout(id);
  }, [onClose, stays]);
  return (
    <div className="restore-note" role="status" aria-live="polite">
      <span>{text}</span>
      {askAgain && <button onClick={() => { onAskAgain(); onClose(); }}>Ask me again on close</button>}
      <button onClick={onClose}>OK</button>
    </div>
  );
}
