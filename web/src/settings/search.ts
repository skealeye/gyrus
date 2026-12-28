/** One searchable control on the Settings page. `section` is the section id it lives in. */
export type SettingEntry = { id: string; section: string; label: string; help: string };

const words = (query: string) => query.toLowerCase().split(/\s+/).filter(Boolean);

/** The ids of the entries a search shows: every word of the query appears in the label or help (any case). Empty → all. */
export function matchSettings(query: string, entries: SettingEntry[]): string[] {
  const ws = words(query);
  return entries.filter((e) => {
    const text = `${e.label} ${e.help}`.toLowerCase();
    return ws.every((w) => text.includes(w));
  }).map((e) => e.id);
}

/** The sections to show, in order: all of them with no search, else only those with a matching entry. */
export function visibleSections(query: string, sectionIds: string[], entries: SettingEntry[]): string[] {
  if (!words(query).length) return sectionIds;
  const shown = new Set(matchSettings(query, entries));
  return sectionIds.filter((id) => entries.some((e) => e.section === id && shown.has(e.id)));
}
