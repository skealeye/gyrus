import { useSettings } from "../theme/SettingsContext";
import { PULSE_OPTIONS } from "../tiles/alerts";
import { SOUND_CHOICES, playSound } from "../ui/sounds";
import { AlertStyleControl } from "./AlertStyleControl";
import { SelectBox, Segmented } from "./controls";
import type { SettingEntry } from "./search";
import type { CardProps } from "./sections";

export const ALERTS_ENTRIES: SettingEntry[] = [
  { id: "alerts-style", section: "alerts", label: "“Your turn” alert", help: "Pulse, steady glow or color only, when a session is waiting for you." },
  { id: "alerts-pulse", section: "alerts", label: "Pulse for", help: "How long a waiting session pulses before it settles to a steady glow: 30 seconds, 2 minutes or until answered." },
  { id: "alerts-sound", section: "alerts", label: "Play a sound", help: "A short sound when a session needs you and Gyrus isn't focused on it: soft chime, ping or knock." },
  { id: "alerts-flash", section: "alerts", label: "Flash the taskbar", help: "Flash Gyrus's taskbar button when a session needs you while Gyrus is in the background." },
];

export function Switch({ label, checked, onChange, disabled }: { label: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} className="set-switch" disabled={disabled} onClick={() => onChange(!checked)}>
      <span className="set-switch-knob" />
    </button>
  );
}

/** Settings › Alerts & sounds: the your-turn alert, how long it pulses, a sound and the taskbar flash. */
export function AlertsCard({ visible }: CardProps) {
  const { settings, update } = useSettings();
  const show = (id: string) => visible.has(id);
  const soundOn = settings.sound !== null;
  const chosen = settings.sound ?? "chime";
  return (
    <section className="set-card" aria-labelledby="h-alerts" data-card="alerts">
      <h2 id="h-alerts">Alerts</h2>
      {show("alerts-style") && (
        <div className="set-group">
          <span className="set-field-label">“Your turn” alert</span>
          <AlertStyleControl />
        </div>
      )}
      {show("alerts-pulse") && (
        <div className="set-group">
          <span className="set-field-label">Pulse for</span>
          <Segmented label="Pulse for" value={settings.pulse} choices={PULSE_OPTIONS} onChange={(pulse) => update({ pulse })} />
          <span className="set-help">After that the session keeps a steady glow until you answer.</span>
        </div>
      )}
      {show("alerts-sound") && (
        <div className="set-row">
          <Switch label="Play a sound" checked={soundOn} onChange={(on) => update({ sound: on ? chosen : null })} />
          <span className="set-field-label">Play a sound</span>
          <span className="set-spacer" />
          <SelectBox label="Sound" value={chosen} options={SOUND_CHOICES} disabled={!soundOn}
            onChange={(v) => { const sound = v as typeof chosen; update({ sound }); playSound(sound); }} />
          <button type="button" className="set-btn set-icon-btn" aria-label="Preview sound" title="Preview sound" onClick={() => playSound(chosen)}>
            <svg width="12" height="12" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 5v14l12-7z" fill="currentColor" /></svg>
          </button>
        </div>
      )}
      {show("alerts-flash") && (
        <div className="set-row">
          <Switch label="Flash the taskbar" checked={settings.flash} onChange={(flash) => update({ flash })} />
          <span className="set-field-label">Flash the taskbar</span>
        </div>
      )}
    </section>
  );
}
