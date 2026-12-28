# Codemander: rename, logo, bundle, installer, integration and updates (Plan 10) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mainframe becomes Codemander: a per-user Windows installer bringing its own Python, with an original logo, opt-in Explorer right-click and `codemander` command, and a daily update check. Built and tested, but not published.

**Architecture:**
- The Python package stays `mainframe` internally; everything the user sees says Codemander.
- **Bundling:** PyInstaller makes a one-folder build with three executables:
  - `Codemander.exe` (GUI, the app);
  - `codemander-hook.exe` (console subsystem, started with CREATE_NO_WINDOW, for the per-session hooks/bridge);
  - `codemander-launch.exe` (GUI, the `codemander` command; hands off and exits).
- **The installer:** Inno Setup 6 (already installed per-user at `%LOCALAPPDATA%\Programs\Inno Setup 6`) wraps that folder, per-user.
- **Opt-in integration** is HKCU registry/PATH, behind an injectable seam.

**Tech Stack:** Python 3.14, PyInstaller (dev dependency), Inno Setup 6, pywebview/WebView2, React 19, pytest, vitest.

**Spec:** `docs/superpowers/specs/2026-10-30-codemander-distribution-design.md`

## Global Constraints

- **No admin:** install, upgrade, opt-in, opt-out and uninstall never need it. All registry writes go under `HKCU`.
- **Tests stay away from real state:** never touch the real `%APPDATA%`, the real registry, PATH, `~/.claude` or Windows Terminal settings. Registry, environment and file roots are injected.
- **Outward-facing steps stop for the user:** no GitHub repository is created, nothing is pushed and nothing is published. Process kills only of processes the task itself started.
- **Data:**
  - Data folder `%APPDATA%\Codemander`.
  - A one-time copy from `%APPDATA%\Mainframe` happens only when the new folder doesn't exist.
  - `instance.json` and lock files are skipped; the old folder is kept with a `MOVED-TO-CODEMANDER.txt` note.
- **Wording:**
  - The UI says "Codemander", never "Mainframe", except in the migration note and the code's internal names.
  - US spelling. Never "field" or "sideline".
- **Copy, verbatim:**
  - "Open in Codemander";
  - "Codemander X.Y is available", "Update", "Later";
  - "Check for updates", "Check now";
  - "Claude Code is needed", "Check again".
- **Opt-in defaults:** both integrations and the desktop shortcut are off by default. The registry/PATH state is the source of truth for the integration toggles.
- **The update check:**
  - `GET https://api.github.com/repos/skealeye/codemander/releases/latest`, at most once a day at startup.
  - Silent on 404, offline or any error, except under "Check now".
  - The installer is verified against the release's `SHA256SUMS` asset before it runs.
  - Off when running from source.
- **License:** "All rights reserved" plus third-party notices, shipped in the bundle and the installer.
- **Commit subjects:** `v0.9.4: Plan 10 task N: …`. The last task bumps to `1.0.0`.

## Review Focus

1. **Migration with an old Mainframe still running, or a half-copied folder:** no data loss, no handoff between old and new. → Task 1 test `test_migration_skips_instance_and_never_repeats`.
2. **Hooks from the bundle:** no console flash, and no slower than today. → Task 4 smoke step measuring hook start time.
3. **Opt-out after opt-in:** it leaves zero registry keys and PATH entries, and the PATH order of other entries is untouched. → Task 5 test `test_toggle_off_restores_path_exactly`.
4. **The update check** with a malformed or older/equal version, a missing checksum or a wrong checksum: it never runs the installer. → Task 7 tests.
5. **Uninstall:** it leaves nothing behind except, if the user chose to keep it, `%APPDATA%\Codemander`. → Task 6 smoke script.

---

### Task 1: Rename to Codemander and migrate data

**Files:**
- Modify: `mainframe/app.py` (APP_ID "Codemander"); `mainframe/__main__.py` (window title, migration call); user-visible strings across `web/src` (grep "Mainframe"); `index.html` title; the close dialog copy.
- Rename: `Mainframe.bat` → `Codemander.bat`.
- Create: `mainframe/migrate.py` and `tests/test_migrate.py`.

**Produces:** `migrate_data(old: Path, new: Path) -> str` returns "copied", "skipped-exists" or "no-old". It copies everything except `instance.json`/`*.lock`, writes the note, and is idempotent.

- [x] **Step 1:** Write the failing tests `test_copies_once`, `test_migration_skips_instance_and_never_repeats`, `test_no_old_folder` and `test_note_written`, plus a vitest guard that no UI string literal contains "Mainframe" (outside tests).
- [x] **Step 2:** Run them and see them FAIL.
- [x] **Step 3:** Implement. The migration runs at startup before any store opens.
- [x] **Step 4:** Full pytest, vitest and build green. Update the memory-free docs that name the launcher (`README`, if present).
- [x] **Step 5:** Commit `v0.9.4: Plan 10 task 1: rename to Codemander`.

### Task 2: Logo options and the icon pipeline

**Files:**
- Create: `docs/design/logo/options/` (3 option PNGs plus `options.html` to compare them); `scripts/make_icons.py` (one source PNG → `assets/icons/codemander.ico` with 16, 24, 32, 48, 64 and 256 px, `web/public/icon-*.png`, and a title-bar PNG); `assets/icons/` (placeholder generated from the current head, cropped without the cobra outline or spark).
- Modify: `mainframe/__main__.py` (window icon); the title bar logo in `web/src`.

**What to draw:** three original pixel-art variants in the emblem's style.
- The hooded commander's head and mask are kept.
- An original snake outline replaces the cobra hood. It must not echo Hasbro's insignia: no hooded-cobra silhouette with ribbed hood bands.
- An original mark replaces the spark: for example a `>` chevron, a ring or a star of its own.
- Also include a head-only icon readable at 16 px.

- [x] **Step 1:** Write the failing test `test_make_icons_sizes` (run the script on a fixture PNG into `tmp_path`; the `.ico` holds all 6 sizes).
- [x] **Step 2:** Run it and see it FAIL.
- [x] **Step 3:** Implement the script, generate the placeholder icons, draw the 3 options (made in code, original, saved as PNG) and wire the window and title-bar icon.
- [x] **Step 4:** Suites green.
- [x] **Step 5:** Commit `v0.9.4: Plan 10 task 2: icon pipeline and logo options`. The controller shows the options to the user after the plan; the pick swaps the source PNG and reruns the script.

### Task 3: Claude Code detection

**Files:**
- Create: `mainframe/claude_detect.py` and `tests/test_claude_detect.py`.
- Modify: `mainframe/desktop_api.py` (`claude_status()`), the session spawn path, and `web/src` (a "Claude Code is needed" screen with a link to Claude Code's install page and "Check again").

**Produces:** `find_claude(env_path: str, candidates: list[Path]) -> Path | None`. It looks on PATH, then in the standard locations (`%USERPROFILE%\.local\bin\claude.exe`, `%APPDATA%\npm\claude.cmd` and `%LOCALAPPDATA%\Programs\claude`, after checking which ones exist on this PC).

- [x] **Step 1:** Write the failing tests `test_found_on_path`, `test_found_in_standard_location`, `test_missing_returns_none`, and a vitest test "missing screen shows and retries".
- [x] **Step 2:** Run them and see them FAIL.
- [x] **Step 3:** Implement. The spawn uses the found path, so an app started from the Start menu with an older PATH still works.
- [x] **Step 4:** Suites green.
- [x] **Step 5:** Commit `v0.9.4: Plan 10 task 3: Claude Code detection`.

### Task 4: The app bundle

**Files:**
- Create: `packaging/codemander.spec` (PyInstaller, one-folder, the three exes); `packaging/build.ps1` (builds the web UI, runs PyInstaller, writes `dist/Codemander/` and records tool versions in `packaging/BUILD.md`); `mainframe/frozen.py` (paths when frozen: the web dist, the fonts, and the hook exe path).
- Modify: `mainframe/launcher.py` (when frozen, hooks and the statusLine run `codemander-hook.exe <args>` instead of `python -m mainframe.bridge`); `pyproject.toml` (a dev extra with pyinstaller).
- Test: `tests/test_frozen.py`.

**Produces:** `hook_command(frozen: bool, exe_dir: Path, python: str) -> list[str]`.

- [x] **Step 1:** Write the failing tests `test_hook_command_source_vs_frozen` and `test_frozen_paths`.
- [x] **Step 2:** Run them and see them FAIL.
- [x] **Step 3:** Implement. Install pyinstaller into the repo `.venv` only, then build.
- [x] **Step 4:** Smoke test, recording the results in `packaging/BUILD.md`:
  - Run `dist/Codemander/Codemander.exe` with a temp `APPDATA` and a temp `HOME`/`USERPROFILE` for the session, so the real `~/.claude` isn't touched.
  - It starts, opens a session in a temp folder, and the hook fires a status change.
  - Time 5 hook starts against the source build.
  - No console window flashes.
  - Stop only the processes you started.
- [x] **Step 5:** Suites green. `dist/` and `build/` are gitignored. Commit `v0.9.4: Plan 10 task 4: app bundle`.

### Task 5: Windows integration (opt-in)

**Files:**
- Create: `mainframe/integration.py` and `tests/test_integration.py`; `web/src/settings/WindowsCard.tsx` (the Windows integration section, registered in `sections.tsx`).
- Modify: `mainframe/desktop_api.py` (`integration_state()`, `set_integration(name, on)`); the launcher entry in `mainframe/__main__.py` (`--launch [path]`: hands off the folder, or the bare window if there's no path, then exits).

**Produces:**
- `Integration(reg, env)` with `context_menu(on: bool)`, `command(on: bool)` and `state() -> {contextMenu, command}`.
- `reg` is a small interface (`set/get/delete` under HKCU) with a winreg implementation and an in-memory fake.
- **The context menu:** keys `Software\Classes\Directory\shell\Codemander` and `...\Directory\Background\shell\Codemander`, labeled "Open in Codemander", with the icon, and command `"<launch exe>" "%V"`.
- **The command:**
  - a per-user bin folder (`%LOCALAPPDATA%\Programs\Codemander\bin`, containing `codemander.exe` = the launch exe) appended to HKCU `Environment\Path`, then a `WM_SETTINGCHANGE` broadcast;
  - `Software\Microsoft\Windows\CurrentVersion\App Paths\codemander.exe`.
- **Running from source:** the toggles are shown but disabled, with "Available in the installed app".

- [x] **Step 1:** Write the failing tests `test_context_menu_on_off`, `test_command_on_off`, `test_toggle_off_restores_path_exactly`, `test_state_reads_registry`, and a vitest test "section shows state and disables from source".
- [x] **Step 2:** Run them and see them FAIL.
- [x] **Step 3:** Implement.
- [x] **Step 4:** Suites green.
- [x] **Step 5:** Commit `v0.9.4: Plan 10 task 5: Windows integration`.

### Task 6: Installer

**Files:**
- Create: `packaging/codemander.iss`; `packaging/LICENSE.txt` ("All rights reserved"); `packaging/THIRD-PARTY-NOTICES.txt` (generated from installed package metadata plus the npm licenses plus the OFL fonts); `packaging/smoke_install.ps1`.
- Modify: `packaging/build.ps1` (adds the ISCC step, producing `dist/Codemander-Setup-<version>.exe` and `SHA256SUMS`).

**The installer:**
- `PrivilegesRequired=lowest`, installing to `{localappdata}\Programs\Codemander`.
- A Start menu entry, plus three unchecked tasks: desktop shortcut, "Open in Codemander", and the `codemander` command. The two integration tasks call `Codemander.exe --integration <name> on` after install, so one code path writes the registry.
- **WebView2:** a check of the registry `pv` value. If missing, it stops with a link.
- **A running Codemander:** detected with an AppMutex `CodemanderAppMutex`, which the app creates. The installer asks the user to close it.
- **Uninstall:** turns both integrations off, removes the files, then asks "Also delete your Codemander settings and saved sessions?" (No by default).

- [x] **Step 1:** Write the failing test `test_app_creates_mutex`, and a test that the `--integration` CLI maps to `Integration`.
- [x] **Step 2:** Run them and see them FAIL.
- [x] **Step 3:** Implement and build.
- [x] **Step 4:** Smoke script (`smoke_install.ps1`):
  - silent install to a temp `/DIR` with the two integration tasks;
  - verify the registry keys and the PATH entry;
  - launch, check, then close (its own process only);
  - silent uninstall (keep data);
  - verify zero leftovers in the registry, PATH and the install folder.

  It runs against this PC's HKCU, but restores any pre-existing values it found and refuses to run if a real Codemander install is present.
- [x] **Step 5:** Suites green. Commit `v0.9.4: Plan 10 task 6: installer`.

### Task 7: Update check

**Files:**
- Create: `mainframe/updates.py` and `tests/test_updates.py`; `web/src/updates/UpdateNote.tsx` (+ test).
- Modify: `mainframe/desktop_api.py` (`check_update(force: bool)`, `install_update()`); `web/src/settings/` (an Updates card: "Check for updates" switch and "Check now"); `settings.json` keys `updateCheck` (default true), `updateLastChecked` and `updateDismissed`.

**Produces:**
- `parse_version`, `is_newer(remote, local)`, `pick_assets(release) -> (installer_url, sums_url) | None`, `due(last_checked, now)`.
- `verify(file, sums_text, name) -> bool`.
- The download goes to `%TEMP%`. After it's verified, `install_update` runs the installer and quits through the normal close flow.

- [x] **Step 1:** Write the failing tests:
  - `test_is_newer_cases` (newer, older, equal, malformed);
  - `test_once_a_day`;
  - `test_404_is_silent`;
  - `test_missing_or_wrong_checksum_never_runs`;
  - `test_off_when_source`;
  - vitest "note shows, Later hides until next version".
- [x] **Step 2:** Run them and see them FAIL.
- [x] **Step 3:** Implement. The HTTP client is injected, and no test touches the network.
- [x] **Step 4:** Suites green.
- [x] **Step 5:** Commit `v0.9.4: Plan 10 task 7: update check`.

### Task 8: Version 1.0.0 and acceptance

- [x] **Step 1:** Bump to `1.0.0` in the six places. Rebuild the bundle and the installer with `packaging/build.ps1` and run the smoke script. All suites green.
- [x] **Step 2:** Add "Plan 10 acceptance (Codemander), 2026-10-30" to `docs/spike-results.md`, every row pending user:
  - rename and data carried over;
  - logo pick;
  - Claude Code missing screen;
  - installer: Start menu, desktop opt-in, both integrations opt-in;
  - right-click on a folder and on a folder background;
  - `codemander` in the Explorer address bar, cmd and Win+R;
  - toggles in Settings;
  - SmartScreen first run;
  - upgrade over the top keeps data and opt-ins;
  - uninstall with keep and with delete;
  - update note (once the repository is public);
  - no console flashes.
- [x] **Step 3:** Write `packaging/RELEASE.md`: how to build, how to publish later (create the repo, upload the installer and `SHA256SUMS`, write release notes including the SmartScreen note). No publishing.
- [x] **Step 4:** Commit `v1.0.0: Codemander ready for acceptance`.
