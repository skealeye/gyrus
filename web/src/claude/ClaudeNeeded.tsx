import { useEffect, useRef, useState } from "react";
import { CLAUDE_SETUP_URL, claudeMissing, type ClaudeApi } from "./claudeModel";
import "./claude.css";

/** Full-window screen shown when Claude Code can't be found. "Check again" asks the app afresh and goes away once found. */
export function ClaudeNeeded({ api, onFound }: { api: ClaudeApi | undefined; onFound: () => void }) {
  const [busy, setBusy] = useState(false);
  const [still, setStill] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  useEffect(() => { btn.current?.focus(); }, []);
  const check = async () => {
    setBusy(true);
    const missing = await claudeMissing(api);
    setBusy(false);
    setStill(missing);
    if (!missing) onFound();
  };
  const openGuide = (e: React.MouseEvent) => {
    if (api?.open_external) {
      e.preventDefault();
      api.open_external(CLAUDE_SETUP_URL).catch(() => {});
    }
  };
  return (
    <div className="claude-needed" role="alertdialog" aria-modal="true" aria-labelledby="claude-needed-title">
      <div className="claude-needed-card">
        <h1 id="claude-needed-title">Claude Code is needed</h1>
        <p>Gyrus runs your Claude Code sessions, but it can't find Claude Code on this PC. Install it, then check again.</p>
        <p><a href={CLAUDE_SETUP_URL} target="_blank" rel="noreferrer" onClick={openGuide}>How to install Claude Code</a></p>
        <button ref={btn} className="btn btn-primary" disabled={busy} onClick={check}>Check again</button>
        {still && !busy && <div className="claude-needed-still" role="status">Still not found.</div>}
      </div>
    </div>
  );
}
