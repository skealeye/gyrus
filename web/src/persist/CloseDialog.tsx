import { useEffect, useRef, useState } from "react";
import { closeCopy, type Working } from "./closeModel";
import "./persist.css";

export type CloseChoiceMade = "keep" | "close";

/**
 * "Close Gyrus?" (spec §3, mockup scene 1). It animates once, as it mounts; picking an option or ticking the box
 * only changes what is selected (the same elements stay, nothing re-mounts). Esc, Cancel and a click outside cancel.
 */
export function CloseDialog({ sessions, working, defaultChoice, onConfirm, onCancel }: {
  sessions: number; working: Working[]; defaultChoice: CloseChoiceMade;
  onConfirm: (choice: CloseChoiceMade, remember: boolean) => void; onCancel: () => void;
}) {
  const [choice, setChoice] = useState<CloseChoiceMade>(defaultChoice);
  const [remember, setRemember] = useState(false);
  const confirmRef = useRef<HTMLButtonElement>(null);
  const cancelRef = useRef(onCancel);
  useEffect(() => { cancelRef.current = onCancel; });
  useEffect(() => {
    confirmRef.current?.focus(); // the keyboard starts on the confirm button
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation(); // never reaches Claude
      cancelRef.current();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);
  const copy = closeCopy(sessions, working.length);
  const option = (value: CloseChoiceMade, title: string, note: string) => (
    <label className="close-opt" data-on={choice === value ? "" : undefined}>
      <input type="radio" name="close-choice" value={value} checked={choice === value} onChange={() => setChoice(value)} />
      <span className="close-dot" aria-hidden />
      <span><b>{title}</b><small>{note}</small></span>
    </label>
  );
  return (
    <div className="close-back" onPointerDown={(e) => { if (e.target === e.currentTarget) onCancel(); }}>
      <div className="close-dialog" role="dialog" aria-modal="true" aria-labelledby="close-title">
        <h2 id="close-title">Close Gyrus?</h2>
        <div className="close-sub">{copy.open}</div>
        {working.length > 0 && (
          <div className="close-warn">
            <b>{copy.working}</b>
            <ul>{working.map((w, i) => <li key={i}><i style={{ background: w.color }} />{w.name}: {w.doing}</li>)}</ul>
            <div className="close-warn-note">Closing stops them partway through. Their conversations are saved; the unfinished reply is lost.</div>
          </div>
        )}
        <div role="radiogroup" aria-label="What happens to the sessions">
          {option("keep", "Keep them for next time", "They reopen where you left off, in the same layout.")}
          {option("close", "Close all sessions", "Next time starts empty. You can still resume any of them from New session.")}
        </div>
        <div className="close-row">
          <label className="close-check"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> Remember my choice</label>
          <span className="close-sp" />
          <button className="btn" onClick={onCancel}>Cancel</button>
          <button ref={confirmRef} className={`btn ${copy.danger ? "btn-danger" : "btn-primary"}`} onClick={() => onConfirm(choice, remember)}>{copy.confirm}</button>
        </div>
        {remember && <div className="close-remember">Gyrus won't ask again unless a session is still working. Change it later in Settings.</div>}
      </div>
    </div>
  );
}
