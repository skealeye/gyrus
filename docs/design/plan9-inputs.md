# Plan 9 inputs (customization + Settings): working note

Facts only, gathered 2026-10-30. Paths relative to D:\Git\Mainframe unless noted. Line numbers are as of this date.
Main spec = `docs/superpowers/specs/2026-10-27-mainframe-design.md` (MS).

## 1. Main spec requirements

MS:258 (§6 item 5): "**Prompt snippets:** saved prompts that can be sent with one click."

MS:269-280 (§6 item 10), verbatim:
- "**Customization:**"
  - "**Themes:** the 10 Comfy themes, with a popover picker that previews on hover. Themes can be edited and saved as new ones, imported and exported."
  - "**Fonts:** UI and terminal font families and sizes, set separately. Ctrl+scroll zooms one tile."
  - "**Colors:** project color, global accent, and a terminal color scheme (importable from Windows Terminal)."
  - "**Styles:**" tile frame: thick, thin, or none / corners: rounded or square / density: compact or roomy / alert style: pulse, glow or color only, with an optional sound
  - "**Layouts:** save your own and restore them." (already shipped in Plan 5; see section 4)

Other customization lines in the MS:
- MS:31 goal: "Feel snappy, with smooth animation, and be deeply customizable (themes, fonts, colors, styles)."
- MS:67 constraint: "**Themes:** reuse Comfy's ten themes and its token model (`D:\Git\Comfy\scripts\theme.py`). The values are copied in `docs/design/mainframe-design-brief.md`."
- MS:84 architecture box: "SQLite: sessions, layout, settings, history index" (the actual app uses JSON files, see section 4).
- MS:291 build order 8: "**Customization panel and themes.**"

§5b (MS:221-250), relevant bullets:
- MS:223 Authority: the Claude Design export is authority on look; every addition is in scope; the spec is authority on behavior.
- MS:234 "**Title bar:** a custom frameless title bar with a "N waiting" pill and a theme chip."
- MS:235 "**List view:** the sidebar is grouped by status, snippets sit at the bottom, and there are Conversation/Terminal tabs."
- MS:240-243 "**Terminal font:** The default is **Cascadia Code**. It's the Windows Terminal font and keeps Mainframe feeling native. / JetBrains Mono is an option. / Both are bundled with the app and never loaded from Google Fonts. The UI font is Segoe UI Variable."
- MS:228-229 your-turn: "The pulse stops after 2 minutes. / The optional sound plays once." (PULSE_SECONDS = 120, web/src/tiles/tileModel.ts:17)

§8 (MS:294-296): "The React state library, the component structure, and the styling approach. The CSS variables must map to Comfy theme tokens."

§9 (MS:303-307): "- [ ] **Settings design.** The export designed only the Appearance section of Settings. The other six sections still need a design pass before phase 8." Also still open: final app name (Codemander leaning), predefined layout presets (MS:309), logo.

Other docs:
- `docs/superpowers/specs/2026-10-29-catch-up-design.md:73`: "**Prompt snippets:** moved out of this plan into the customization plan, where saved settings and the Settings panel live (my call; the user didn't mention snippets)."
- `docs/followups.md:85`: "Close dialog: ... 'Change it later in Settings' before Settings exists." (The close dialog already promises Settings as the home for the close choice.)
- Brief `docs/design/mainframe-design-brief.md:95`: snippets example "run the tests and fix failures". :100-110 Customization section (same four groups as the MS, plus "Dark (default), light, and several presets").

## 2. Theme tokens

### The 10 themes (brief :115-126; Comfy scripts/theme.py `_ROWS`, lines 19-46)
Comfy Dark (default), GitHub Light, GitHub Dark, One Dark, Dracula, Tokyo Night, Nord, Catppuccin Mocha, Gruvbox Dark, Solarized Light. Light ones: GitHub Light, Solarized Light (the `light` flag).

### Token names
- The brief gives 12 (mainframe-design-brief.md:115): `page well card hover border text bright muted accent ok warn err`.
- Comfy `TOKENS` (theme.py:10) has 17: `page well card hover border text bright muted faint accent accent_hover accent_dark accent_light on_accent ok warn err`, plus a `light` bool per theme.
- Comfy `tokens()` adds derived ones (strong_border, disabled_bg, ok_bg/warn_bg/err_bg via mix(card, status, 0.22; 0.12 Solarized, 0.14 Nord, 0.16 Gruvbox), *_text via readable() to 4.5:1, control_edge, etc.). Comfy's values were hand-tuned for contrast (comment at theme.py:14-24). The brief copies only 12 and its hex values match theme.py.
- The export derives extras in `docs/design/claude-design/Main.dc.html` `renderVals` (see `claude-design-summary.md` "Theme tokens"): `light` (page luminance > 0.4), `onAccent/onOk/onWarn/onErr` (#101113 if luminance > 0.22 else #fff), `accentSoft` = accent+2e, `chip` (well on dark, card on light), `shadow`, status tints (work: accent 29/73; idle: muted 1f; ok: ok 1f; turn: warn 24/80/73; perm: err 73 glow), project colors p.* (violet 9775fa, teal 20c997, lime 94d82d, pink f06595, cyan 3bc9db; bg 1c/26, line 99/cc), radii frame/panel 12/8 (2/2 when square).

### Example: Comfy Dark, all 17 tokens (theme.py:20-21)
page #1a1b1e, well #141517, card #25262b, hover #2c2e33, border #373a40, text #c1c2c5, bright #e9ecef, muted #909296, faint #5c5f66, accent #228be6, accent_hover #339af0, accent_dark #1c3a5c, accent_light #4dabf7, on_accent #ffffff, ok #69db7c, warn #ffc078, err #ff8787. light=False.
(For comparison, GitHub Light: page #f6f8fa well #eaeef2 card #ffffff hover #f3f4f6 border #d0d7de text #24292f bright #1f2328 muted #57606a faint #8c959f accent #0969da ok #197c36 warn #916100 err #cf222e.)

### Mainframe `web/src/theme.css` (14 lines) defines, in `:root`
| Var | Value now | Maps to token | Note |
|---|---|---|---|
| --page (L2) | #1a1b1e | page | |
| --well (L3) | #141517 | well | |
| --card (L4) | #25262b | card | |
| --border (L5) | #373a40 | border | |
| --text (L6) | #c1c2c5 | text | |
| --bright (L7) | #e9ecef | bright | |
| --muted (L8) | #909296 | muted | |
| --accent (L9) | #228be6 | accent | |
| --ok (L10) | #69db7c | ok | |
| --warn (L11) | #ffc078 | warn | |
| --err (L12) | #ff8787 | err | |
| --font-ui (L13) | "Segoe UI", system-ui, sans-serif | (font setting, not a token) | spec says Segoe UI Variable |

Gaps:
- `--hover` is missing (the token exists; the brief and export use it). Today hover is faked with `color-mix(in srgb, var(--card) 80%, var(--bright))` (index.css, `.btn:hover`).
- `--faint`, `accent_hover/_dark/_light`, `on_accent` and the `light` flag are missing. Text on filled accent/danger buttons is hard-coded `#101113` (index.css `.new-session`, `.btn-primary`, `.btn-danger`); light themes need on-accent / on-err.
- Variables not in theme.css: `--pc` (project color, set inline on .tile, Tile.tsx:282), `--c`, `--sc`, `--vtn` (inline), `--glow`, `--ring`, `--alert-ring`, `--out-shadow` (defined in component CSS, derived from status colors).
- Catch up has its own private palette, not linked to the theme: `web/src/catchup/catchup.css:4-5` `--cu-page #0b0c0f, --cu-card #171a20, --cu-border #272b33, --cu-text #c9ced8, --cu-muted #7c8494, --cu-bright #f1f3f7, --cu-warn #e3b341, --cu-blue #58a6ff` (about 40 uses). Its font is hard-coded `13px/1.45 "Segoe UI"` (catchup.css:7).
- Hard-coded colors outside theme.css (46 hex literals in non-test files): index.css (`#58a6ff` drop outline/tint, `#0c0d10` view-transition background, `#101113` button text, shadows), layout/layout.css, picker/FolderPicker.css, tiles/Tile.css, tiles/Conversation.css (`.prose pre` #0c0d10, L14), TerminalPane.tsx:44 (`#0c0d10`), tiles/tileModel.ts:15-16 (`PROJECT_COLORS` 6 + `SWATCHES` 8; mirrored in mainframe/projects.py:9).
- Status colors already go through vars: tileModel.ts `STATE_COLOR` = working accent, your_turn warn, permission err, idle/starting muted (matches the brief's token roles).
- Radii (6/9/10/12 px) and motion durations are literals; no corner or density variable exists.
- The export's `chip` and status tints have no equivalent yet (color-mix in CSS, or compute in JS).
- Var usage counts across web/src: muted 58, bright 52, accent 45, border 39, card 22, text 20, well 17, err 16, warn 15, ok 14, page 2, font-ui 8.

## 3. Claude Design export: Settings / Appearance

Files (under `docs/design/claude-design/`):
- `Settings.dc.html` (source, 37 KB, static, hard-coded Comfy Dark hex, does not re-theme)
- `preview/Settings.html` (rendered)
- `canvas.json` (board placement; row 2)
- `Main.dc.html` (templated; holds the theme picker, the 10-theme table and `renderVals`)
- `preview/Main_picker-open.html` (theme picker popover open)
- `ThemeDracula.dc.html`, `ThemeGitHubLight.dc.html`, `ThemeTokyoNight.dc.html` (+ `preview/` copies; wrappers over Main)
- Summary: `docs/design/claude-design-summary.md` ("Settings: Appearance" :162-190; "Settings" gaps :254-259; font caveats :284-290)
- Picker spec: `docs/design/mainframe-design-brief.md:135-139`

Layout (Settings.dc.html): full page on a 1600x1000 board; its own custom title bar (min/max/close, L29-31); back button "Back to sessions" (L20); "Search settings" box (L26); left nav `aria-label="Settings sections"` (L36), 32 px rows, selected one `aria-current="page"`; right pane `<h1>Appearance` (L47, 20 px/600) with four cards, each headed by an 11 px uppercase muted `<h2>`:
1. `#h-theme` (L54) Theme: 5x2 theme grid + "Import..." + "Duplicate and edit"; built-in themes read-only; token table with 12 swatches + hex, with role labels (accent = Working, ok = Send / remote on, warn = Your turn, err = Permission).
2. `#h-fonts` (L94) Fonts: dropdowns `#f-ui` (Interface: Segoe UI Variable, 9 pt) and `#f-term` (Terminal: Cascadia Code, 10 pt); size controls "Interface size" / "Terminal size" (L98, L101); live terminal sample (L103; its stack puts JetBrains Mono first); hint "Ctrl+scroll zooms one tile; Ctrl+0 resets".
3. `#h-colors` (L112) Colors: Global accent (theme-default blue, violet, cyan, teal, pink, indigo, plus "Custom..."; L115-121; the accent also colors Working; ok/warn/err stay locked to the theme); Project colors (8 swatches; new sessions take the next unused one); Terminal color scheme ("Match theme", "Import from Windows Terminal...", 8-color strip).
4. `#h-styles` (L146) Styles: Tile frame (Thick frame / Thin border / "None · color strip", with thumbnails; L150); Corners Rounded/Square (L160); Density Compact/Roomy (L167); Your-turn alert Pulse / Steady glow / Color only (L176); "Play a sound" switch (L182), "Soft chime" picker, preview button (L186).

The other six section names (nav hrefs, L37-43): Alerts & sounds (#alerts), Sessions & startup (#sessions), Keyboard shortcuts (#shortcuts), Prompt snippets (#snippets), Remote access (#remote), Windows integration (#windows). Only Appearance is designed (summary :165, :255; MS:307).

Theme picker (Main.dc.html, preview/Main_picker-open.html): popover from the top-bar theme chip, 2x5 grid built with `<sc-for>`; hover previews live, click keeps, Esc cancels (brief :135-139). The live preview works only inside Claude Design, so the behavior has to be built. The brief says the picker also opens from Settings > Appearance.

Props the export varies: `theme` (10), `alert` (pulse/glow/color), `corners` (rounded/square) (summary :8-15). Tile-frame and density variants and the "Soft chime" sound are shown only in Settings, never rendered on tiles.

## 4. Existing user settings today (file / key)

Data dir: `%APPDATA%\Mainframe\` (`mainframe/app.py:10 data_dir()`; wired in `mainframe/__main__.py:33-60`). Files: instance.json, recent.json, projects.json, limits.json, sessions.json, ran.json, layouts.json, app.json. Store pattern: atomic tmp+replace writes; refuse to overwrite an unreadable file (sessions.py `_JsonFile`, layouts.py `LayoutStore`). The pywebview bridge is `mainframe/desktop_api.py`.

| Setting | Where | Key | Code |
|---|---|---|---|
| Motion (on / reduced / system, default on) | browser `localStorage` | `mainframe.motion`, applied to `html[data-motion]` at startup | web/src/ui/motion.ts:5-25. No UI writes it yet (only a read; the one `setItem` in the app is the Catch up one). About 25 CSS rules key off `html[data-motion="reduced"]`; JS checks `dataset.motion` (field/motion.ts:40, CatchUp.tsx:22, AgentList.tsx:28) |
| Catch up cards/list | `localStorage` | `mf-catchup-view` = "list" or "cards" | web/src/catchup/CatchUp.tsx:11,16,208 |
| Close-window choice (ask / keep / close) | app.json | `onClose` | mainframe/sessions.py:131-148 `AppPrefs`, CLOSE_CHOICES L12; desktop_api.py:144 `close_prefs`, :147 `set_close_prefs`; web restore.ts:10 `CloseChoice`; App.tsx:818 |
| Project custom name | projects.json, keyed by normcase(folder) | `name` | mainframe/projects.py `set_name`; desktop_api.py:91 |
| Project color | projects.json | `color` (hex; palette `SWATCHES` projects.py:9, tileModel.ts:15-16) | projects.py `set_color`; desktop_api.py:100 |
| Remote default per project | projects.json | `remote` (bool) | projects.py `set_remote` (saved by the hub) |
| Verbose default per project | projects.json | `verbose` (bool) | projects.py `set_verbose` |
| Active layout | layouts.json | `active` ("auto", built-in or custom id) | layouts.py `_clean` L78-105; web/src/field/savedLayouts.ts |
| Custom layouts | layouts.json | `custom[]` (id, name, cols, rows, zones) | layouts.py `valid_layout` L46 |
| Sideline open | layouts.json | `sidelineOpen` | |
| Swap-out mode (auto/manual) | layouts.json | `swapOut` | |
| "Fill empty slots" | layouts.json | `fill` | |
| Folder to slot | layouts.json | `slots` {normcase(folder): int} | |
| Pinned folders | layouts.json | `pinned` [normcase(folder)] | |
| Restore-on-launch sessions | sessions.json | list of {cwd, name, claudeId, model, effort, verbose, slot, minimized, pinned} | sessions.py valid_session L19-43 |
| Recent folders | recent.json | list | mainframe/recent.py |
| Conversation vs Terminal | in memory per tile, this run only | | web/src/tiles/Tile.tsx:76 |
| Alert behavior (pulse for 120 s, then steady glow) | hard-coded | `PULSE_SECONDS = 120` | web/src/tiles/tileModel.ts:17,65 `alertLevel`; rendered as `data-alert` on .tile (Tile.tsx:283) and chips (Sideline.tsx:36) |
| Tile S/M/L sizes | REMOVED | | field-sideline spec (2026-10-28) :5, :88 "S/M/L are gone as sizes". The export's S/M/L control is obsolete. Pop-out/full view use `data-view` (Tile.tsx:284) |

Not present anywhere yet: theme choice, accent override, fonts and sizes, terminal color scheme, tile frame, corners, density, alert style or sound, snippets, shortcut remapping. There is no general settings store: app.json holds only `onClose`. The spec's "SQLite settings" never materialized; the app uses JSON files. Motion and the Catch up view live in localStorage (the WebView2 profile), outside the data dir and invisible to Python.

## 5. Terminal and UI fonts/colors today

- xterm options: `web/src/TerminalPane.tsx:43-44`: `new Terminal({ fontFamily: FONT, fontSize: 14, scrollback: 10_000, cursorBlink: true, theme: { background: "#0c0d10" } })`. `FONT` = `'"Cascadia Code", "Cascadia Mono", Consolas, monospace'` (L12). Only `background` is set in `theme`; foreground, cursor, selection and the 16 ANSI colors are xterm defaults. Options are fixed at construction: no live re-theme path, no Ctrl+scroll zoom, no `term.options.*` writes. Addons: fit, webgl (toggled with visibility, L52-80), search. Fit and pty resize go through tiles/sizes.ts and `RESIZE_SETTLE_MS` (TerminalPane.tsx:13); a font-size change would need `fit.fit()` plus the existing pty resize path.
- Fonts are not bundled: no @font-face, `web/public` holds only favicon.svg and icons.svg, `web/index.html` has no font links. The app relies on installed Cascadia Code / Segoe UI / JetBrains Mono (the spec, MS:243, says bundle).
- UI font: `--font-ui: "Segoe UI", system-ui, sans-serif` (theme.css:13), applied on body (index.css:4). Spec and export want "Segoe UI Variable".
- Other hard-coded stacks: JetBrains Mono for kbd (index.css:30, FolderPicker.css:62, :79); Cascadia Code for inline code/pre (Conversation.css:13-14), agents.css:49, Tile.css:94; Catch up `13px/1.45 "Segoe UI"` (catchup.css:7). UI sizes are fixed px (10 to 14) with no scale variable; the export's 9 pt interface size has no counterpart.
- The terminal-like dark `#0c0d10` is hard-coded in three places (TerminalPane.tsx:44, Conversation.css:14, index.css view-transition background).

## 6. Prompt snippets: built or designed

- Built: nothing. No code mentions snippets under mainframe/ or web/src/ (no desktop-api method, store or UI).
- Designed:
  - Spec: MS:258 (feature 5), MS:235 (list view), Settings nav section "Prompt snippets" (`#snippets`, Settings.dc.html:41), brief :95.
  - Export list view `docs/design/claude-design/ListView.dc.html:96-100` (+ `preview/ListView.html`): bottom of the 280 px left sidebar, under a top border; header "SNIPPETS" (11 px uppercase muted) with a 22x22 "+" button (`aria-label="Add snippet"`, L97), then three one-click snippet buttons with the tooltip "Send to comfy" (sends to the selected session). Summary :135.
  - Not designed: the snippet editor (Settings > Prompt snippets), snippets in the tile view (it has no snippets area), whether Enter is appended, variables, ordering, per-project scope. No sample snippet text exists besides the brief's "run the tests and fix failures".
- Mainframe has no List view yet (the export's Tiles/List control and sidebar are unbuilt), so the sidebar has no host today. Catch up (shipped, cards/list) is a different screen.
- Send mechanism to reuse: `client.send(sid, data)` (TerminalPane.tsx:86-87) writes raw bytes to the pty, so a snippet would be its text plus "\r".

## Key gaps for the Plan 9 design (observations, not decisions)
1. No central settings store. app.json (holds only `onClose`) is the natural host; decide whether to move the localStorage keys (`mainframe.motion`, `mf-catchup-view`) into it.
2. theme.css has 11 of 17 tokens; no --hover, --on-accent, --faint or light flag. Catch up's `--cu-*` palette and about 46 hard-coded hexes bypass theming.
3. xterm needs a full theme object (fg, bg, cursor, selection, 16 ANSI) from tokens plus runtime option updates for font family and size; fonts need bundling.
4. The export covers only Appearance; six sections have names only. Settings also needs homes for: the close choice (promised in followups.md:85), motion, the Catch up view default, and layout management (has its own modal today, in web/src/layout/).
5. Obsolete in the export: the S/M/L tile-size control (removed in Plan 5).
6. Style options (tile frame, corners, density, alert style/sound) have no CSS hooks except `data-alert` on tiles; corner radii are literals.
