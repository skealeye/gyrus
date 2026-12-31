import { useEffect, useState } from "react";
import { useSettings } from "../theme/SettingsContext";
import { announceUpdate, installUpdate, updateApi, updatesView, type UpdatesCardState } from "../updates/updateModel";
import { Switch } from "./AlertsCard";
import type { SettingEntry } from "./search";
import type { CardProps } from "./sections";

export const UPDATES_ENTRIES: SettingEntry[] = [
  { id: "updates-check", section: "updates", label: "Check for updates", help: "Look for a newer Gyrus once a day. Nothing but the request itself is sent." },
  { id: "updates-now", section: "updates", label: "Check now", help: "Look for a newer Gyrus right away. When there is one, Update to installs it and reopens Gyrus." },
];

/** Settings › Updates: the daily-check switch, Check now and, when a check finds one, Update to X. From source there is
 *  no check, so the switch is disabled. */
export function UpdatesCard({ visible }: CardProps) {
  const { settings, update } = useSettings();
  const [supported, setSupported] = useState(false);
  const [state, setState] = useState<UpdatesCardState>({ phase: "idle", info: null });
  useEffect(() => { updateApi()?.update_supported?.().then(setSupported, () => {}); }, []);
  const view = updatesView(state);

  const checkNow = () => {
    setState({ phase: "checking", info: null });
    const p = updateApi()?.check_update?.(true);
    const done = (info: UpdatesCardState["info"]) => {
      setState({ phase: "idle", info: info ?? { status: "error" } });
      announceUpdate(info ?? null); // the title-bar note shows it too
    };
    if (!p) return done(null);
    p.then(done, () => done(null));
  };

  const install = () => {
    setState((s) => ({ ...s, phase: "installing", result: undefined }));
    void installUpdate(updateApi).then((result) => setState((s) => ({ ...s, phase: "idle", result })));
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
          <button type="button" className="set-btn" disabled={!supported || view.checkDisabled} onClick={checkNow}>Check now</button>
          <span className="set-help" role="status" aria-live="polite">{view.line}</span>
          {view.button && (
            <button type="button" className="set-btn" disabled={view.installDisabled} onClick={install}>{view.button}</button>
          )}
        </div>
      )}
    </section>
  );
}
