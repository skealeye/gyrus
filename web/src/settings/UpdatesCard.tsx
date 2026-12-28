import { useEffect, useState } from "react";
import { useSettings } from "../theme/SettingsContext";
import { checkLine, updateApi } from "../updates/updateModel";
import { Switch } from "./AlertsCard";
import type { SettingEntry } from "./search";
import type { CardProps } from "./sections";

export const UPDATES_ENTRIES: SettingEntry[] = [
  { id: "updates-check", section: "updates", label: "Check for updates", help: "Look for a newer Gyrus once a day. Nothing but the request itself is sent." },
  { id: "updates-now", section: "updates", label: "Check now", help: "Look for a newer Gyrus right away." },
];

const FAILED = "Couldn't check for updates";

/** Settings › Updates: the daily-check switch and Check now. From source there is no check, so the switch is disabled. */
export function UpdatesCard({ visible }: CardProps) {
  const { settings, update } = useSettings();
  const [supported, setSupported] = useState(false);
  const [line, setLine] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { updateApi()?.update_supported?.().then(setSupported, () => {}); }, []);

  const checkNow = () => {
    setBusy(true);
    setLine("");
    const p = updateApi()?.check_update?.(true);
    const done = (text: string) => { setBusy(false); setLine(text); };
    if (!p) return done(FAILED);
    p.then((r) => done(checkLine(r) || FAILED), () => done(FAILED));
  };

  return (
    <section className="set-card" aria-labelledby="h-updates" data-card="updates">
      <h2 id="h-updates">Updates</h2>
      {visible.has("updates-check") && (
        <div className="set-win-row">
          <Switch label="Check for updates" checked={supported && settings.updateCheck} disabled={!supported}
            onChange={(updateCheck) => update({ updateCheck })} />
          <div className="set-win-text">
            <span className="set-field-label">Check for updates</span>
            <span className="set-help">{supported ? UPDATES_ENTRIES[0].help : "Updates come from git when running from source"}</span>
          </div>
        </div>
      )}
      {visible.has("updates-now") && (
        <div className="set-row">
          <button type="button" className="set-btn" disabled={!supported || busy} onClick={checkNow}>Check now</button>
          <span className="set-help" role="status" aria-live="polite">{line}</span>
        </div>
      )}
    </section>
  );
}
