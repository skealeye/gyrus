import type { ComponentType } from "react";
import type { SettingEntry } from "./search";
import { ALERTS_ENTRIES, AlertsCard } from "./AlertsCard";
import { SESSIONS_ENTRIES, SessionsCard } from "./SessionsCard";
import { SHORTCUTS_ENTRIES, ShortcutsCard } from "./ShortcutsCard";
import { COLORS_ENTRIES, ColorsCard } from "./ColorsCard";
import { FONTS_ENTRIES, FontsCard } from "./FontsCard";
import { STYLES_ENTRIES, StylesCard } from "./StylesCard";
import { THEME_ENTRIES, ThemeCard } from "./ThemeCard";
import { SNIPPETS_ENTRIES, SnippetsCard } from "./SnippetsCard";
import { WINDOWS_ENTRIES, WindowsCard } from "./WindowsCard";
import { UPDATES_ENTRIES, UpdatesCard } from "./UpdatesCard";

// The Settings page is built from these two lists. To add a card: write the component (it gets CardProps) and its
// search entries, then add one CARDS row. To add a section: one SECTIONS row (its nav link and heading).

export type SettingsSection = { id: string; title: string };

/** Nav order. Only the sections in scope are listed (Remote access comes later). */
export const SECTIONS: SettingsSection[] = [
  { id: "appearance", title: "Appearance" },
  { id: "alerts", title: "Alerts & sounds" },
  { id: "sessions", title: "Sessions & startup" },
  { id: "shortcuts", title: "Keyboard shortcuts" },
  { id: "snippets", title: "Prompt snippets" },
  { id: "windows", title: "Windows integration" },
  { id: "updates", title: "Updates" },
];

export type CardProps = {
  /** The ids of this card's entries the search shows (all of them with no search). */
  visible: Set<string>;
  /** The page was opened to do something in this card (e.g. "theme-rename"). */
  focus?: string;
  /** The page was opened with "+ New snippet": the snippets card starts one and focuses its name, once. */
  newSnippet?: boolean;
};

export type SettingsCard = {
  id: string;
  section: string;
  /** Column in a two-column section (Appearance: theme and fonts left, colors and styles right). */
  column: 0 | 1;
  entries: SettingEntry[];
  Card: ComponentType<CardProps>;
};

export const CARDS: SettingsCard[] = [
  { id: "theme", section: "appearance", column: 0, entries: THEME_ENTRIES, Card: ThemeCard },
  { id: "fonts", section: "appearance", column: 0, entries: FONTS_ENTRIES, Card: FontsCard },
  { id: "colors", section: "appearance", column: 1, entries: COLORS_ENTRIES, Card: ColorsCard },
  { id: "styles", section: "appearance", column: 1, entries: STYLES_ENTRIES, Card: StylesCard },
  { id: "alerts", section: "alerts", column: 0, entries: ALERTS_ENTRIES, Card: AlertsCard },
  { id: "sessions", section: "sessions", column: 0, entries: SESSIONS_ENTRIES, Card: SessionsCard },
  { id: "shortcuts", section: "shortcuts", column: 0, entries: SHORTCUTS_ENTRIES, Card: ShortcutsCard },
  { id: "snippets", section: "snippets", column: 0, entries: SNIPPETS_ENTRIES, Card: SnippetsCard },
  { id: "windows", section: "windows", column: 0, entries: WINDOWS_ENTRIES, Card: WindowsCard },
  { id: "updates", section: "updates", column: 0, entries: UPDATES_ENTRIES, Card: UpdatesCard },
];

/** Every searchable entry, from every card. */
export const ALL_ENTRIES: SettingEntry[] = CARDS.flatMap((c) => c.entries);
