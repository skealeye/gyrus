import { useEffect, useMemo, useState } from "react";
import { createNote, INSTALLING, installUpdate, onUpdateFound, updateApi, whenApiReady } from "./updateModel";
import "./updates.css";

/** The top bar's update note: "Gyrus X.Y is available" with Update and Later. The page asks once the desktop api is there;
 *  a Check now in Settings that finds one brings it up too. */
export function UpdateNote() {
  const note = useMemo(() => createNote(updateApi), []);
  const [version, setVersion] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    const drop = whenApiReady(updateApi, () => { void note.check(false).then(() => { if (live) setVersion(note.version()); }); });
    const stop = onUpdateFound((info) => { note.offer(info); if (live) setVersion(note.version()); });
    return () => { live = false; drop(); stop(); };
  }, [note]);

  if (!version) return null;
  const later = () => { note.later(); setVersion(note.version()); };
  const update = () => {
    setBusy(true);
    setMessage(INSTALLING);
    void installUpdate(updateApi).then((r) => {
      setBusy(false);
      setMessage(r.ok ? "" : r.message ?? "The update didn't start");
    });
  };
  return (
    <div className="update-note" role="status">
      <span>{message || `Gyrus ${version} is available`}</span>
      <button type="button" className="update-btn update-btn-strong" disabled={busy} onClick={update}>Update</button>
      <button type="button" className="update-btn" disabled={busy} onClick={later}>Later</button>
    </div>
  );
}
