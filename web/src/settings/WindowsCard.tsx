import { useEffect, useState } from "react";
import { Switch } from "./AlertsCard";
import type { SettingEntry } from "./search";
import type { CardProps } from "./sections";
import { WINDOWS_ROWS, windowsRows, type IntegrationName, type IntegrationState } from "./windowsModel";

export const WINDOWS_ENTRIES: SettingEntry[] = WINDOWS_ROWS.map((r) => ({
  id: `windows-${r.name}`, section: "windows", label: r.label, help: r.help,
}));

type Api = {
  integration_state?: () => Promise<IntegrationState>;
  set_integration?: (name: string, on: boolean) => Promise<IntegrationState>;
};
const api = (): Api | undefined => (window as { pywebview?: { api?: Api } }).pywebview?.api;
const OFF: IntegrationState = { available: false, contextMenu: false };

/** Settings › Windows integration: one opt-in switch, disabled with a note when run from source. */
export function WindowsCard({ visible }: CardProps) {
  const [state, setState] = useState<IntegrationState>(OFF);
  useEffect(() => { api()?.integration_state?.().then(setState, () => {}); }, []);

  const toggle = (name: IntegrationName, on: boolean) => {
    api()?.set_integration?.(name, on).then(setState, () => {});
  };

  return (
    <section className="set-card" aria-labelledby="h-windows" data-card="windows">
      <h2 id="h-windows">Windows integration</h2>
      {windowsRows(state).filter((r) => visible.has(`windows-${r.name}`)).map((r) => (
        <div className="set-win-row" key={r.name}>
          <Switch label={r.label} checked={r.checked} disabled={r.disabled} onChange={(on) => toggle(r.name, on)} />
          <div className="set-win-text">
            <span className="set-field-label">{r.label}</span>
            <span className="set-help">{r.note ?? r.help}</span>
          </div>
        </div>
      ))}
    </section>
  );
}
