# Settings and customization (Plan 9) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Settings page (Appearance, Alerts & sounds, Sessions & startup, Keyboard shortcuts) and a title-bar theme chip; every color, font and style in the app follows the chosen settings live.

**Architecture:** A Python `SettingsStore` (`settings.json`) behind the desktop API is the single source; the frontend keeps a settings context that writes CSS variables on `<html>` (cached in localStorage for the first paint) and pushes terminal options to every xterm. Themes are data (`web/src/theme/`), derived values are computed in TS. The page itself follows the export `docs/design/claude-design/Settings.dc.html`.

**Tech Stack:** Python 3, pywebview, React 19 + TypeScript, xterm.js 6, pytest, vitest.

**Spec:** `docs/superpowers/specs/2026-10-30-settings-customization-design.md` (inputs: `docs/design/plan9-inputs.md`; export preview: `docs/design/claude-design/preview/Settings.html`)

## Global Constraints

- The export rules the look; the spec rules behavior. Copy from the export verbatim where it has copy.
- Nothing restarts or disturbs a running session to apply a setting; terminals reflow only.
- Warn/err/ok keep their theme meaning; the accent only colors Working, focus rings and primary buttons.
- `settings.json` written atomically; a file that exists but can't be read is never overwritten; unknown keys are kept.
- No color literals outside theme data: every UI color comes from CSS variables (the shared vars, color-mix of them, or per-project `--pc`).
- No network fonts: Cascadia Code and JetBrains Mono are bundled (SIL OFL; include their license files).
- Reduced motion (`html[data-motion="reduced"]`) honored everywhere; UI wording never "field"/"sideline"; US spelling.
- Values: text size Small/Normal/Large/Larger = 90/100/115/130%; density roomy ≈ 125% spacing; pulse duration 30 s / 2 min (default) / until answered; sounds Soft chime, Ping, Knock (off by default); taskbar flash on by default; Ctrl+, opens Settings; Ctrl+scroll zooms one terminal, Ctrl+0 resets (not saved).
- Theme file format: JSON `{name, light, page, well, card, hover, border, text, bright, muted, accent, ok, warn, err}`.
- Tests never touch the real `%APPDATA%\Mainframe` or Windows Terminal settings.

## Review Focus

1. **First paint:** the app must never flash the default theme before the saved one (localStorage cache applied before React renders). → Task 2 test "boot vars come from the cache".
2. **Light themes:** text on accent/err buttons, terminal colors and Catch up must be readable on GitHub Light and Solarized Light. → Task 2 test "on-accent text meets 4.5:1 for every built-in"; Task 3 grep check.
3. **Hover preview then Esc/leave** restores exactly the applied theme (including the accent override). → Task 5 test "preview restores".
4. **An unreadable settings.json** at launch: defaults apply and nothing is written over it. → Task 1 test `test_unreadable_never_overwritten`.
5. **Ctrl+scroll** must not leak to the page or other tiles, and Ctrl+0 must not break typing (only when the tile has focus). → Task 4 test "zoom is per tile".

---

### Task 1: Settings store and API

**Files:** Create `mainframe/settings.py`; Modify `mainframe/desktop_api.py`, `mainframe/__main__.py`; Test `tests/test_settings.py`, `tests/test_desktop_api.py`

**Produces:**
- `SettingsStore(path)`: `load() -> dict` (missing/corrupt → `{}`; unreadable → `OSError`), `update(patch: dict) -> dict` (shallow-merge top-level keys, `None` deletes a key; atomic; refuses to write over an unreadable file; returns the stored dict).
- Migration in `load_with_migration(store, app_prefs) -> dict`: if `onClose` is absent, copy it from `app.json`'s `onClose` once.
- Desktop API: `settings() -> dict | {"unreadable": True}`, `update_settings(patch) -> dict`; `close_prefs`/`set_close_prefs` now read/write `settings.json` key `onClose`.
- Desktop API `wt_schemes() -> list[dict]` (Task 6 fills it; stub returns `[]` now).
- [x] **Step 1:** Failing tests: `test_missing_loads_empty`, `test_update_merges_and_deletes`, `test_unknown_keys_kept`, `test_unreadable_never_overwritten`, `test_migrates_on_close_once`, `test_close_prefs_use_settings`.
- [x] **Step 2:** `.venv/Scripts/python -m pytest tests/test_settings.py tests/test_desktop_api.py -q` → FAIL. **Step 3:** Implement (model on `LayoutStore`). **Step 4:** PASS; full suite green.
- [x] **Step 5:** Commit `v0.8.0: Plan 9 task 1: settings store`.

### Task 2: Themes, derivation and live application

**Files:** Create `web/src/theme/themes.ts`, `web/src/theme/derive.ts`, `web/src/theme/settings.ts` (+ tests), `web/src/theme/SettingsContext.tsx`; Modify `web/src/main.tsx`, `web/src/theme.css`, `web/src/ui/motion.ts`

**Produces:**
- `BUILTIN_THEMES: Theme[]` — the 10 Comfy themes, 12 tokens + `light`, values from `D:\Git\Comfy\scripts\theme.py` (`_ROWS`). `type Theme = {name, light, page, well, card, hover, border, text, bright, muted, accent, ok, warn, err}`.
- `deriveVars(theme, opts: {accent: string | null}) -> Record<string, string>` — every CSS variable: the 12 tokens, plus `--faint`, `--accent-hover`, `--on-accent`, `--on-ok`, `--on-warn`, `--on-err` (readable on the fill at ≥ 4.5:1), `--chip`, status tints; accent override applied.
- `terminalTheme(vars | scheme) -> ITheme` — xterm background/foreground/cursor/selection/16 ANSI from the theme (derived to read well on dark and light) or from an imported scheme.
- `type Settings` with defaults; `readSettings(raw) -> Settings` (validates, fills defaults); `applyVars(vars)` writes to `<html>`; boot: `bootVars()` reads the localStorage cache (`mainframe.themeVars`) and applies before render; the motion setting moves into `Settings.motion` (migrated once from `mainframe.motion`).
- `SettingsProvider` / `useSettings()` → `{settings, update(patch), preview(themeName | null)}`; `update` calls `api.update_settings`, applies at once, refreshes the cache.
- [x] **Step 1:** Failing tests: "ten built-ins with all tokens", "on-accent text meets 4.5:1 for every built-in", "accent override replaces accent everywhere", "terminal theme readable on light themes", "readSettings fills defaults and drops bad values", "boot vars come from the cache", "motion migrates once".
- [x] **Step 2:** `npm --prefix web test -- --run theme` → FAIL. **Step 3:** Implement; wire provider in `main.tsx`; terminals take `terminalTheme` (live via `term.options.theme`). **Step 4:** All suites + build green.
- [x] **Step 5:** Commit `v0.8.0: Plan 9 task 2: themes and live settings`.

### Task 3: Every color from the theme

**Files:** Modify every CSS file and TS/TSX file with color literals (inventory in `docs/design/plan9-inputs.md` §2: index.css, catchup/catchup.css, layout/layout.css, picker/FolderPicker.css, tiles/Tile.css, tiles/Conversation.css, persist/persist.css, agents/agents.css, TerminalPane.tsx, view-transition backgrounds); `web/src/tiles/tileModel.ts` and `mainframe/projects.py` keep project swatches as data.

- Replace literals with the shared variables (Catch up's `--cu-*` palette maps onto them; `#101113` button text → `--on-accent`/`--on-err`; `#0c0d10` → terminal background var).
- Add a vitest guard `web/src/theme/noLiterals.test.ts` that scans `web/src/**/*.css` and component files for `#rgb`/`#rrggbb` literals outside `theme/` and the project-swatch data, and fails listing offenders.
- [x] **Step 1:** Write the guard test → FAIL (lists today's ~46 literals). **Step 2:** Replace them. **Step 3:** Guard PASS; full suites + build green; screenshot check in a throwaway headless page on Comfy Dark and GitHub Light (delete afterwards).
- [x] **Step 4:** Commit `v0.8.0: Plan 9 task 3: every color from the theme`.

### Task 4: Fonts, text size and terminal zoom

**Files:** Add `web/public/fonts/` (Cascadia Code, JetBrains Mono woff2 + OFL texts); Create `web/src/theme/fonts.ts` (+ test); Modify `web/src/index.css` and every CSS file with a font-size, `web/src/TerminalPane.tsx`

- `--font-ui`, `--font-mono`, `--text-scale`; every interface `font-size` becomes `calc(var(--text-scale) * Npx)` (guard test like Task 3 for bare px font sizes).
- Terminal family/size from settings applied live to every terminal (`term.options.fontFamily/fontSize` then fit).
- `zoomStep(size, deltaY) -> size` clamped 8–32; Ctrl+wheel over a terminal zooms that tile only and prevents default; Ctrl+0 resets when that terminal has focus.
- [x] **Step 1:** Failing tests: "text scale values", "zoomStep clamps", "zoom is per tile" (pure state map), font-size guard. **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** All suites + build green. **Step 5:** Commit `v0.8.0: Plan 9 task 4: fonts and zoom`.

### Task 5: Settings page, Theme card and theme chip

**Files:** Create `web/src/settings/SettingsPage.tsx`, `settings.css`, `ThemeCard.tsx`, `ThemeChip.tsx`, `search.ts` (+ test); Modify `web/src/App.tsx`

- Page per the export: back button, title, Search settings, left nav (only the four sections in scope), Esc closes, Ctrl+, and a gear button open; one overlay at a time with Catch up/gallery/picker.
- `matchSettings(query, entries) -> visible entry ids` (label + help text, case-insensitive); empty sections hidden.
- Theme card: 5×2 grid + custom themes; hover previews (`preview(name)`), leaving/Esc restores; click applies; Duplicate and edit → name prompt inline, token table with color inputs (live), rename, delete (custom only); Import… (file input, validates the theme format) / Export (download JSON).
- Theme chip in the title bar: popover with the same grid, hover preview, click applies, Esc restores.
- [x] **Step 1:** Failing tests: "search matches labels and help", "preview restores" (pure preview state), "theme import validates". **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** All suites + build green. **Step 5:** Commit `v0.8.0: Plan 9 task 5: settings page and themes`.

### Task 6: Fonts, Colors and Styles cards

**Files:** Create `web/src/settings/FontsCard.tsx`, `ColorsCard.tsx`, `StylesCard.tsx`, `styles.ts` (+ test); Modify `mainframe/desktop_api.py` (`wt_schemes`), `web/src/tiles/Tile.css`, `web/src/index.css`; Test `tests/test_wt_schemes.py`

- Fonts card per export with live preview box.
- Colors: Theme accent / swatches / Custom…; project palette display; terminal scheme Match theme / imported schemes; **Import from Windows Terminal…** lists schemes from WT `settings.json` (`%LOCALAPPDATA%\Packages\Microsoft.WindowsTerminal_*\LocalState\settings.json` and the unpackaged `%LOCALAPPDATA%\Microsoft\Windows Terminal\settings.json`; JSON with comments tolerated; button disabled when none found); picking one stores it in settings.
- Styles: frame (thick/thin/none-strip), corners, density, your-turn alert style, animations — as `html` data attributes (`data-frame`, `data-corners`, `data-density`, `data-alert`) consumed by CSS.
- [x] **Step 1:** Failing tests: pytest `test_reads_packaged_and_unpackaged`, `test_tolerates_comments`, `test_missing_returns_empty`; vitest "styles map to data attributes". **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** All suites + build green. **Step 5:** Commit `v0.8.0: Plan 9 task 6: fonts, colors and styles`.

### Task 7: Alerts & sounds, Sessions & startup, Keyboard shortcuts

**Files:** Create `web/src/settings/AlertsSection.tsx`, `SessionsSection.tsx`, `ShortcutsSection.tsx`, `web/public/sounds/` (three short license-clean sounds + notice); Modify `web/src/tiles/tileModel.ts` (pulse duration from settings), `web/src/App.tsx` (sound + flash on new your-turn), `mainframe/desktop_api.py` (`flash_taskbar()` via `FlashWindowEx`, Windows only, guarded); Test vitest `alerts.test.ts`, pytest for `flash_taskbar` with an injected user32

- Alert style (shared control), pulse duration, Play a sound (choice + preview), Flash the taskbar.
- Sound/flash fire once per new your-turn/permission, only when Mainframe isn't focused on that session (window unfocused, or another tile focused).
- Sessions & startup: When closing (Ask/Keep/Close all; same store as the dialog), New sessions start in (last folder's parent / fixed folder with Browse).
- Keyboard shortcuts: read-only list from one shared table that the shortcut code also uses.
- [x] **Step 1:** Failing tests: "pulse duration options", "alert fires once per new waiting", "not when focused on that session", "shortcut table matches handlers", pytest flash. **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** All suites + build green. **Step 5:** Commit `v0.8.0: Plan 9 task 7: alerts, sessions and shortcuts`.

### Task 8: Version and acceptance prep

- [x] **Step 1:** Bump to `0.9.0` (mainframe/__init__.py, pyproject.toml, web/package.json, package-lock top two, web/src/version.ts, tests/test_app.py); all suites and build green.
- [x] **Step 2:** Add "Plan 9 acceptance (settings), 2026-10-30" to `docs/spike-results.md`, "pending user": each theme incl. light; hover preview + restore; duplicate/edit/import/export; theme chip; accent override; fonts + text size + Ctrl+scroll/Ctrl+0; WT scheme import; frame/corners/density/alert style/animations; pulse duration, sound, taskbar flash; close choice in Settings; new-session folder; shortcuts list; no flash of the default theme at launch.
- [x] **Step 3:** Commit `v0.9.0: Plan 9 settings ready for acceptance`.
