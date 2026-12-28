import { useSettings } from "../theme/SettingsContext";
import type { Settings } from "../theme/settings";
import { AlertStyleControl } from "./AlertStyleControl";
import { Segmented, type Choice } from "./controls";
import type { SettingEntry } from "./search";
import type { CardProps } from "./sections";

export const STYLES_ENTRIES: SettingEntry[] = [
  { id: "styles", section: "appearance", label: "Styles",
    help: "Tile frame: thick frame, thin border or none with a color strip. Corners: rounded or square. Density: compact or roomy." },
  { id: "styles-alert", section: "appearance", label: "“Your turn” alert", help: "Pulse, steady glow or color only, when a session is waiting for you." },
  { id: "styles-motion", section: "appearance", label: "Animations", help: "On, or reduced to stop pulsing and movement." },
];

const FRAMES: { value: Settings["frame"]; label: string }[] = [
  { value: "thick", label: "Thick frame" }, { value: "thin", label: "Thin border" }, { value: "strip", label: "None · color strip" },
];
const CORNERS: Choice<Settings["corners"]>[] = [{ value: "rounded", label: "Rounded" }, { value: "square", label: "Square" }];
const DENSITY: Choice<Settings["density"]>[] = [{ value: "compact", label: "Compact" }, { value: "roomy", label: "Roomy" }];
const MOTION: Choice<Settings["motion"]>[] = [
  { value: "on", label: "On" }, { value: "reduced", label: "Reduced" }, { value: "system", label: "Match Windows" },
];

/** Settings › Appearance › Styles: tile frame, corners, density, the your-turn alert and animations. */
export function StylesCard(_props: CardProps) {
  const { settings, update } = useSettings();
  return (
    <section className="set-card" aria-labelledby="h-styles" data-card="styles">
      <h2 id="h-styles">Styles</h2>
      <div className="set-group">
        <span className="set-field-label">Tile frame</span>
        <div className="set-frames" role="radiogroup" aria-label="Tile frame">
          {FRAMES.map((f) => (
            <button key={f.value} type="button" role="radio" aria-checked={settings.frame === f.value} className="set-frame" onClick={() => update({ frame: f.value })}>
              <span className="set-frame-mini" data-frame={f.value} aria-hidden>
                <span className="set-frame-body" />
                <span className="set-frame-head" />
              </span>
              {f.label}
            </button>
          ))}
        </div>
      </div>
      <div className="set-two">
        <div className="set-group">
          <span className="set-field-label">Corners</span>
          <Segmented label="Corners" value={settings.corners} choices={CORNERS} onChange={(corners) => update({ corners })} />
        </div>
        <div className="set-group">
          <span className="set-field-label">Density</span>
          <Segmented label="Density" value={settings.density} choices={DENSITY} onChange={(density) => update({ density })} />
        </div>
      </div>
      <div className="set-group">
        <span className="set-field-label">“Your turn” alert</span>
        <AlertStyleControl />
      </div>
      <div className="set-group">
        <span className="set-field-label">Animations</span>
        <Segmented label="Animations" value={settings.motion} choices={MOTION} onChange={(motion) => update({ motion })} />
        <span className="set-help">Reduced stops the pulse and the movement of tiles.</span>
      </div>
    </section>
  );
}
