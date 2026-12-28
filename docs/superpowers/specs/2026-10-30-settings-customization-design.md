# Settings and customization (Plan 9): design

**Status:** the user chose to skip the questions ("proceed") on 2026-10-30, so this is built from the main spec and the Claude Design export. Every call not in those is marked **(my call)** for the user to check.

**Authority:** the export's `docs/design/claude-design/Settings.dc.html` (preview `docs/design/claude-design/preview/Settings.html`) rules the look; the main spec (`2026-10-27-mainframe-design.md` §5b, §6 item 10, §8) rules behavior. Inputs gathered in `docs/design/plan9-inputs.md`.

## 1. Why

- The main spec's goal: "deeply customizable (themes, fonts, colors, styles)".
- Settings are scattered or missing today: the close choice has no home (the close dialog promises "Change it later in Settings"), animations can't be turned off from the UI, and only the terminal background follows any theme.

## 2. Scope

**In this plan**
- The Settings page (shell, search, navigation) with these sections: **Appearance**, **Alerts & sounds**, **Sessions & startup**, **Keyboard shortcuts**.
- ~~A theme chip in the title bar~~: built, then removed on 2026-10-30 at the user's request ("i dont think we need the switches in the top toolbar (changing from settings is fine)").
- A single settings store, applied live.

**Later (my call)**
- **Prompt snippets** get their own plan next (Plan 9b): they need a design of their own (where they're sent, editing, per-project scope), and the export's snippets sit in a List view the app doesn't have.
- **Remote access** and **Windows integration** come with the tray/Explorer/installer plan. Until then those two sections aren't shown.

**Anti-goals**
- Anything that restarts or disturbs a running session to apply a setting.
- A theme or font change that leaves parts of the app in the old colors (hard-coded colors must go).
- Alert meaning changing with the theme: warn, err and ok keep their theme meaning; the accent only colors Working (export copy).
- Losing settings to a half-written or unreadable file.

## 3. The Settings page

- **Opening:** a gear button in the title bar and **Ctrl+,** **(my call)**. It covers the whole window like the export (back button, title, search box); sessions keep running underneath. **Esc** or the back button closes it.
- **Navigation:** the left list of sections; clicking scrolls to it. **Search settings** filters to the controls whose label or help text matches and hides empty sections.
- **Everything applies at once** and is saved; there is no Save button.

## 4. Appearance

### Theme
- The **10 built-in themes** from Comfy (`D:\Git\Comfy\scripts\theme.py`; values in `docs/design/mainframe-design-brief.md`) in the export's 5×2 grid. Clicking a card applies it across the whole app (the user dropped hover preview on 2026-10-30: "i want to click into the theme to see an update"). Built-ins are read-only.
- **Duplicate and edit** makes a copy with a new name and opens its token table for editing (color inputs per token). Custom themes appear after the built-ins and can be renamed and deleted.
- **Import…** reads and **Export** writes Mainframe's own theme file: JSON with `name`, `light` and the 12 tokens of the table below **(my call)**. The other values the app needs (faint text, accent hover, text on accent) are derived from those 12. Comfy isn't changed and Mainframe keeps its own theme choice (Comfy has no theme files to share) **(my call)**. Export is offered for any theme.
- **Token table** as in the export: page, well, card, hover, border, text, bright, muted, accent, ok, warn, err, with their meanings.
- **No theme chip:** themes are changed only from Settings (the user removed the title-bar chip, 2026-10-30).
- **Complete token coverage:** every color in the app comes from theme variables (today about 46 hard-coded colors bypass them, Catch up has its own palette, and button text is a fixed color). Light themes (GitHub Light, Solarized Light) must be fully readable, terminals included.

### Fonts
- **Interface:** family (Segoe UI Variable default; Segoe UI; system) and **text size**: Small / Normal (default, today's sizes) / Large / Larger = 90 / 100 / 115 / 130% **(my call)**. It scales all interface text proportionally (every font size becomes relative to one scale variable); spacing stays, since Density covers space; terminals use the Terminal size.
- **Terminal:** family (**Cascadia Code** default; **JetBrains Mono**; Consolas) and size. Cascadia Code and JetBrains Mono are **bundled** with the app (never loaded from the web; both are under the SIL Open Font License).
- A live preview box as in the export.
- **Ctrl+scroll** over a tile zooms only that tile's terminal; **Ctrl+0** resets it. Per-tile zoom isn't saved **(my call)**.
- Font changes apply to open terminals at once (they reflow; nothing restarts).

### Colors
- **Global accent:** **Theme accent** (default: each theme uses its own accent token) or one of the export's swatches / **Custom…**. A picked accent is one global setting: it stays when you switch themes and overrides every theme's accent, custom ones included; choosing Theme accent again hands control back to the theme. Hover previews show the theme with the current accent setting **(my call)**. The accent colors Working, focus rings and primary buttons.
- **Project colors:** the palette new sessions take colors from, shown as in the export; a tile's color is still changed from its right-click menu **(my call: the palette itself isn't editable in this plan)**.
- **Terminal color scheme:** **Match theme** (default; the 16 ANSI colors, background, foreground, cursor and selection derived from the theme) or a scheme imported from **Windows Terminal** (reads the schemes in Windows Terminal's `settings.json`; imported schemes are kept in Mainframe's settings). A strip previews the 8 base colors.

### Styles
- **Tile frame:** thick frame (today's) / thin border / none with a color strip.
- **Corners:** rounded / square.
- **Density:** compact (today's) / roomy (more padding and header height) **(my call on how much: about 25% more)**.
- **"Your turn" alert:** pulse (today's) / steady glow / color only. With the "none · color strip" frame, the alert shows on the strip (pulsing, glowing, or just turning the warn color) **(my call)**.
- **Animations:** on (default) / reduced — the existing motion setting, now in the UI **(my call: placed under Styles)**.

## 5. Alerts & sounds

- **"Your turn" alert** style (same control as in Styles, shown in both places) and **how long it pulses** (default 2 minutes, the current value; options 30 s, 2 min, until answered) **(my call)**.
- **Play a sound** when a session needs you: off by default; sounds: Soft chime, Ping, Knock **(my call: three short bundled sounds)**; a play button previews. The sound plays once per alert, and only when Mainframe isn't focused on that session.
- **Flash the taskbar** when Mainframe is in the background and a session needs you: on by default **(my call; main spec §5b mentions it)**.

## 6. Sessions & startup

- **When closing Mainframe:** Ask / Keep sessions for next time / Close all sessions — the same choice as the close dialog's Remember (fulfils the "Change it later in Settings" promise).
- **New sessions start in:** the last used folder's parent (today's behavior) or a fixed folder **(my call)**.
- Catch up's cards/list choice stays a toggle in Catch up, and layouts stay in the layout gallery; neither moves into Settings **(my call)**.

## 7. Keyboard shortcuts

- A read-only list of Mainframe's shortcuts (Ctrl+Shift+K, Ctrl+Shift+H, Ctrl+J, Ctrl+N, Ctrl+Shift+B, Ctrl+Shift+L, Ctrl+Alt+1–9, Ctrl+, , Ctrl+scroll, Ctrl+0), with a note that every other key goes to Claude. Rebinding isn't in this plan **(my call)**.

## 8. Data

- **One settings file:** `%APPDATA%\Mainframe\settings.json`, written atomically; a file that exists but can't be read is never overwritten (same rule as the other stores); unknown keys are kept.
- **Moves in:** the close choice (from `app.json`) and the motion setting (from localStorage) migrate on first run; the old places are read once and then left alone.
- **Theme application:** CSS variables on the root, set before the first paint so the app never flashes the default theme.

## 9. Constraints

- **Speed:** hover preview and applying a theme are instant (variables only, no reload).
- **Wording:** plain words, US spelling, never "field" or "sideline".
- **Reduced motion** honored everywhere, including the Settings page.
- **Light themes:** all text meets normal contrast; the terminal follows.

## 10. Calls I made (for the user to check)

- Snippets moved to their own plan next; Remote access and Windows integration sections hidden until the tray plan.
- Ctrl+, opens Settings; it covers the window like the export.
- Theme files are Mainframe's own JSON (12 tokens + light); Comfy unchanged. Export on any theme; project palette not editable here.
- One global accent override (or Theme accent); interface text size 90–130% scales text only.
- Per-tile zoom not saved.
- Density roomy ≈ 25% more space; Animations toggle under Styles.
- Alert pulse duration options, three bundled sounds (off by default), taskbar flash on by default.
- New-session folder option; shortcuts list is read-only.

## 11. Left to the builder

- The settings store shape and the desktop API calls; component structure.
- How hard-coded colors are replaced and how the xterm theme is derived from tokens.
- Font bundling mechanics and the sound files (short, license-clean).
- Reading Windows Terminal's settings (its usual locations; a missing file disables the button).
- Tests: pytest for the store and the Windows Terminal reader; vitest for theme derivation, settings search, migration and the alert timing.
