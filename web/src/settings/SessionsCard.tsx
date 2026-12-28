import { useEffect, useState } from "react";
import { useSettings } from "../theme/SettingsContext";
import type { CloseChoice } from "../persist/restore";
import { Segmented, type Choice } from "./controls";
import { CLOSE_PREF_CHOICES, announceClosePref } from "./closePref";
import type { SettingEntry } from "./search";
import type { CardProps } from "./sections";
import type { AutoSleep } from "../field/sleep";

export const SESSIONS_ENTRIES: SettingEntry[] = [
  { id: "sessions-close", section: "sessions", label: "When closing Gyrus", help: "Ask, keep your sessions for next time, or close all sessions. The close dialog's Remember my choice sets the same thing." },
  { id: "sessions-folder", section: "sessions", label: "New sessions start in", help: "The folder picker opens in the last used folder's parent, or in a fixed folder you choose." },
  { id: "sessions-sleep", section: "sessions", label: "Put idle sessions to sleep after", help: "A minimized session that sits idle this long is put to sleep: Claude exits to free memory, and its tab stays in the sideline. Click it to wake it with its conversation. Never while it works, waits on you or runs agents." },
];

type Api = { close_prefs?: () => Promise<string>; set_close_prefs?: (v: string) => Promise<string>; pick_folder?: () => Promise<string | null> };
const api = (): Api | undefined => (window as { pywebview?: { api?: Api } }).pywebview?.api;
const asChoice = (v: unknown): CloseChoice => (v === "keep" || v === "close" ? v : "ask");

const SLEEP: Choice<AutoSleep>[] = [{ value: "15m", label: "15 min" }, { value: "30m", label: "30 min" }, { value: "1h", label: "1 h" }, { value: "2h", label: "2 h" }, { value: "off", label: "Off" }];
const START: Choice<"last" | "fixed">[] = [{ value: "last", label: "Last used folder's parent" }, { value: "fixed", label: "A fixed folder" }];

/** Settings › Sessions & startup. */
export function SessionsCard({ visible }: CardProps) {
  const { settings, update } = useSettings();
  const [onClose, setOnClose] = useState<CloseChoice>("ask");
  const [fixed, setFixed] = useState(settings.newSessionFolder !== null);

  useEffect(() => { api()?.close_prefs?.().then((v) => setOnClose(asChoice(v)), () => {}); }, []);

  const chooseClose = (choice: CloseChoice) => {
    setOnClose(choice);
    announceClosePref(choice);
    api()?.set_close_prefs?.(choice)?.catch?.(() => {});
  };
  const browse = async () => {
    const folder = await api()?.pick_folder?.().catch(() => null);
    if (folder) update({ newSessionFolder: folder });
  };

  return (
    <section className="set-card" aria-labelledby="h-sessions" data-card="sessions">
      <h2 id="h-sessions">Sessions</h2>
      {visible.has("sessions-close") && (
        <div className="set-group">
          <span className="set-field-label">When closing Gyrus</span>
          <Segmented label="When closing Gyrus" value={onClose} choices={CLOSE_PREF_CHOICES} onChange={chooseClose} />
        </div>
      )}
      {visible.has("sessions-folder") && (
        <div className="set-group">
          <span className="set-field-label">New sessions start in</span>
          <Segmented label="New sessions start in" value={fixed ? "fixed" : "last"} choices={START}
            onChange={(v) => { setFixed(v === "fixed"); if (v === "last") update({ newSessionFolder: null }); }} />
          {fixed && (
            <div className="set-row">
              <span className="set-path" title={settings.newSessionFolder ?? undefined}>{settings.newSessionFolder ?? "No folder chosen yet"}</span>
              <button type="button" className="set-btn" onClick={() => void browse()}>Browse…</button>
            </div>
          )}
          {fixed && !settings.newSessionFolder && <span className="set-help">Until you choose one, the picker opens in the last used folder's parent.</span>}
        </div>
      )}
      {visible.has("sessions-sleep") && (
        <div className="set-group">
          <span className="set-field-label">Put idle sessions to sleep after</span>
          <Segmented label="Put idle sessions to sleep after" value={settings.autoSleep} choices={SLEEP} onChange={(autoSleep) => update({ autoSleep })} />
          <span className="set-help">Only minimized sessions that are idle: never while Claude works, waits on you or runs agents.</span>
        </div>
      )}
    </section>
  );
}
