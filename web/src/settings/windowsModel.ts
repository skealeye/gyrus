export type IntegrationName = "contextMenu";
export type IntegrationState = { available: boolean; contextMenu: boolean };

export const NOT_INSTALLED = "Available in the installed app";

export const WINDOWS_ROWS: { name: IntegrationName; label: string; help: string }[] = [
  {
    name: "contextMenu",
    label: "Add “Open in Gyrus” to the folder right-click menu",
    help: "On Windows 11 it shows under “Show more options”.",
  },
];

export type WindowsRow = { name: IntegrationName; label: string; help: string; checked: boolean; disabled: boolean; note: string | null };

/** What the Windows integration switches show: the saved state, and disabled with a note when run from source. */
export function windowsRows(state: IntegrationState): WindowsRow[] {
  return WINDOWS_ROWS.map((r) => ({
    ...r,
    checked: state.available && state[r.name],
    disabled: !state.available,
    note: state.available ? null : NOT_INSTALLED,
  }));
}
