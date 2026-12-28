import { useSettings } from "../theme/SettingsContext";
import type { Settings } from "../theme/settings";
import { Segmented, type Choice } from "./controls";

export const ALERT_CHOICES: Choice<Settings["alert"]>[] = [
  { value: "pulse", label: "Pulse" },
  { value: "glow", label: "Steady glow" },
  { value: "color", label: "Color only" },
];

/** The "Your turn" alert style (pulse / steady glow / color only). It is one setting shown in two cards: Styles and Alerts & sounds. */
export function AlertStyleControl() {
  const { settings, update } = useSettings();
  return <Segmented label="Your turn alert" value={settings.alert} choices={ALERT_CHOICES} onChange={(alert) => update({ alert })} />;
}
