# Codemander: rename, logo, Windows integration and installer (Plan 10): design

**Status (2026-10-31):** the app was later renamed **Gyrus** (v1.0.4); see the open items in `2026-10-27-mainframe-design.md` section 9. This document is kept as written, under the Codemander name.

**Status:** agreed with the user in conversation on 2026-10-30. Items the user didn't decide are marked **(my call)**.

## 1. Why

- Mainframe has been a personal tool run from `D:\Git\Mainframe` with a `.bat`. The user now wants to **distribute it to other people** ("this will be distributed, so not just for me").
- That needs four things:
  - a real name (**Codemander**, the user's choice);
  - a logo that is safe to ship;
  - an installer that brings everything with it;
  - two optional ways to launch it on a folder.

## 2. What the user decided

- **Name:** "Codemander", with the "claude cobra commander" logo idea.
- **No tray:** closing stays exactly as today, with the close dialog (keep sessions for next time / close all). There is no tray icon, no tray notifications and no background running ("i dont want to overcomlicate this, no tray, closing is the way its closed now"). This replaces the main spec's "closing hides to tray".
- **Reopening:** from cmd or a shortcut.
- **Explorer right-click (opt-in):** right-click a folder, open a session there.
- **The `codemander` command (address bar, cmd, Win+R): dropped by the user on 2026-10-30 after the address-bar launch didn't work: "still not working lets drop this feature the right click open in codemander is fine". Removed in v1.0.2; the installer cleans it up on old installs (§8).**
- **Distributed:** an installer for other people.
- **Where it comes from:** "from git". New versions come from the project's GitHub; the update mechanism was left to me.
- **Logo:** redesign as part of this plan ("yes"), after I flagged that the current emblem echoes Hasbro's Cobra insignia and carries Anthropic's spark.

## 3. Goals, non-goals and anti-goals

**Goals**
- Someone with only Windows and Claude Code installs Codemander from one file and it works.
- Existing users (this PC) keep their settings, layouts, project names and colors, and saved sessions through the rename.
- The right-click item is off until the user turns it on, and turning it off removes every trace. (The `codemander` command was dropped, §8.)

**Non-goals**
- A tray icon, background running or toast notifications.
- macOS or Linux.
- A Microsoft Store listing.
- Silent auto-updates.

**Anti-goals**
- **Anything needing admin rights** to install, update, opt in or uninstall.
- **Debris:** leaving registry keys, PATH entries or files behind after uninstall or opt-out.
- **Lost data:** losing or splitting the user's data during the rename (e.g. half in `Mainframe`, half in `Codemander`).
- **Hidden network use:** network calls other than the update check, which the user can turn off.
- **Others' trademarks** in the shipped logo, icon or name.

## 4. Rename to Codemander

- **The name everywhere the user sees it:**
  - window title, about/version text, Settings, the close dialog and other copy;
  - Start menu entry, installer and uninstaller;
  - the `codemander` command;
  - the Python package or entry point name **(builder's call)**.
- **Data folder:** `%APPDATA%\Codemander` **(my call)**.
  - **First run:** if `%APPDATA%\Codemander` doesn't exist and `%APPDATA%\Mainframe` does, the contents are copied over once and the old folder is left in place. A note file in it says where the data went. Copying rather than moving keeps a fallback.
  - **The single-instance handoff file:** it moves with the data, so an old Mainframe and a new Codemander never hand off to each other **(builder confirms)**.
- **Per-session Claude settings and hooks** (the bridge, the statusLine wrapper) point at the installed app, not at the repo `.venv`.
- **WebView2 data:** WebView2's own profile (where localStorage lives, holding the theme cache and Catch up view) moves with the app's identity. The theme cache is rebuilt from `settings.json` on first launch, so nothing is lost beyond one first paint.
- **The repo and folder name** (`D:\Git\Mainframe`) **are unchanged** in this plan **(my call)**. The GitHub repository is `github.com/skealeye/codemander` (the user's account, like their other repos) **(my call)**.
- **The `Mainframe.bat` launcher:** stays for running from source, renamed `Codemander.bat` **(my call)**.

## 5. Logo

- **Keep:** the user's hooded commander with the eye mask (`docs/design/logo/emblem-*.png`).
- **Replace two parts with original artwork:**
  - **The outer red cobra-hood outline,** which is very close to Hasbro's Cobra insignia, becomes an original snake form.
  - **The orange Claude spark** on the hood becomes an original mark (e.g. a chevron, a `>` prompt or a star of the app's own) **(my call on direction)**.
- **Process:** I produce 3 options as pixel-art mockups in the same style. The user picks one, and the pick may be refined once.
- **Sizes:**
  - the full emblem;
  - a simplified head-only icon readable at 16 and 32 px;
  - a multi-size `.ico` (16, 24, 32, 48, 64, 256) for the exe, installer, Start menu and window/taskbar icon;
  - a small title-bar version.
- **Not using:** the Claude/Anthropic name or marks anywhere in the logo or name. Text like "for Claude Code" is fine as plain description.

## 6. App bundle

- A Windows build that contains its own Python runtime, the web UI build and the fonts, with no `.venv`, Node or git needed.
  - The bundler is the builder's choice: PyInstaller or similar, one-folder build, chosen for reliable ConPTY/pywinpty and pywebview support.
- **What the user must already have:**
  - **Claude Code.** At startup, if `claude` can't be found, Codemander shows a clear screen saying Claude Code is needed, with a link to its install page and a "Check again" button, and doesn't crash.
  - **WebView2 runtime.** It is built into Windows 11 and on most up-to-date Windows 10 PCs. If it's missing, the installer stops with a message and a link to Microsoft's download page. It does no downloading of its own **(my call, keeps install free of network use)**.
- **Hooks:** the per-session hook and bridge commands must work from the bundle (today they run `python -m mainframe.bridge` from the venv). Running hooks must stay as fast as or faster than today, and must never flash console windows (the Plan 7 lesson).

## 7. Installer

- **Per user, no admin:**
  - installs under `%LOCALAPPDATA%\Programs\Codemander`;
  - adds a Start menu shortcut, and a desktop shortcut that is an opt-in checkbox, unchecked **(my call)**;
  - registers an uninstaller in Windows' Apps list (per-user).
- **Opt-in checkbox, unchecked by default:**
  - **"Add 'Open in Codemander' to the folder right-click menu".**
  - (The "Let me type `codemander`..." checkbox was dropped in v1.0.2, see §8.)
- **Upgrades:** installing a newer version over an older one keeps the opt-ins and all data. If Codemander is running, the installer asks the user to close it first. It never kills it **(my call)**.
- **Uninstall:**
  - removes the app, the shortcuts and both integrations;
  - asks whether to also delete the user's settings and saved sessions, defaulting to keep **(my call)**.
- **Code signing:** none for now **(my call; costs money yearly)**. Windows SmartScreen will warn on first run ("More info → Run anyway"), and the release notes say so. The build should be ready to add signing later.
- **Building it:** one command in the repo produces the installer. The tool is the builder's choice, e.g. Inno Setup. It must run on this PC and record its tool versions.

## 8. Windows integration (right-click only, opt-in)

- **Where it's switched:** the installer checkbox, and **Settings › Windows integration** (the section held back in Plan 9 appears now). The toggle applies at once and needs no admin.
- **Right-click "Open in Codemander":**
  - shown when right-clicking a folder, and when right-clicking the empty background inside a folder;
  - starts a session in that folder;
  - if Codemander is running, the session opens in the running window (today's single-instance handoff); otherwise Codemander starts with that session;
  - uses the per-user registry (`HKCU\Software\Classes`), with the app icon;
  - Windows 11 shows it under "Show more options". Adding it to the modern top-level menu needs a signed package, so not now **(my call)**.
- **The `codemander` command: dropped (dropped by the user on 2026-10-30 after the address-bar launch didn't work: "still not working lets drop this feature the right click open in codemander is fine").**
  - v1.0.0 and v1.0.1 shipped it (a PATH entry, an App Paths key, `bin\codemander.exe` made by a small stub). v1.0.2 no longer builds or ships the stub and removes the Settings switch and the installer checkbox.
  - **Cleanup of old installs:** every install/upgrade and every uninstall runs `Codemander.exe --integration command off` (hidden, idempotent, a no-op when it was never on). It removes our exact PATH entry, `App Paths\codemander.exe`, the `bin` folder and the markers. `--integration command on` is refused (exit 1).

## 9. Updates

- **Releases** are published on the GitHub repository's Releases page: one installer file per version, plus notes.
- **The check:** at startup, at most once a day, Codemander asks GitHub's public releases API for the latest version.
  - If it's newer, a small dismissible note in the top bar reads "Codemander X.Y is available" with **Update** and **Later**.
  - **Later** hides it until the next version.
- **Update** downloads the installer to a temp folder, checks its size and SHA-256 against the release's published checksum, then asks to close Codemander and runs the installer. The close dialog applies as usual.
- **Settings › Updates:** "Check for updates" on (default) / off, plus a "Check now" button **(my call)**.
- **Failures:** offline, rate limits and errors stay silent except under Check now.
- **No telemetry:** the only data sent is the request itself.
- **Running from source:** there's no update check when running from source (`Codemander.bat` / `python -m`). Those users pull from git.
- **Publishing:** creating the public GitHub repository and publishing a release are **outward-facing steps that stop for the user's go-ahead**. The plan builds everything up to them.

## 10. Versioning

- The first Codemander release is **v1.0.0** **(my call)**: the app is feature-complete for the user's needs, and the rename is a natural line.
- The version stays in the existing six places (`mainframe/__init__.py`, `pyproject.toml`, `web/package.json`, the top two `web/package-lock.json` entries, `web/src/version.ts`, `tests/test_app.py`), and the installer and the update check read it from the same source.

## 11. Constraints

- **Wording:** plain words, US spelling, never "field" or "sideline".
- **Tests:** never touch the real `%APPDATA%`, the registry, PATH or `~/.claude`. Registry, PATH and file operations go behind injectable seams.
- **Reversible integration:** every registry write is under HKCU and is removed by its toggle-off and by uninstall.
- **Performance:** cold start of the bundled app should be no slower than today's (5+ s). The splash-screen TODO stays separate (`docs/followups.md`).

## 12. Calls I made (for the user to check)

- **Data and repo:**
  - The data folder becomes `%APPDATA%\Codemander`; old data is copied once and the old folder kept.
  - The repo folder name is unchanged; the GitHub repo is named `codemander`.
- **Logo:** three original options to pick from. The spark is replaced by an original mark.
- **Installer:**
  - the desktop shortcut is opt-in;
  - the installer asks to close a running copy rather than killing it;
  - uninstall keeps data unless the user says otherwise;
  - no code signing for now, so SmartScreen warns once;
  - no WebView2 download: if it is missing, the installer stops with a link to Microsoft's page (§6).
- **Integration:**
  - the right-click item appears under "Show more options" on Windows 11;
  - the `codemander` command was dropped in v1.0.2 (§2, §8).
- **Updates and version:**
  - a daily update check with Update/Later, a checksum check and an off switch;
  - none when running from source;
  - the first release is v1.0.0.

## 13. Settled after the builder check (my calls)

- **Placeholder icon:** the rename, bundle and installer work proceeds with a placeholder icon made from the current head. The chosen logo replaces it before v1.0.0 is published.
- **The plan's end point:** the plan ends at "built, tested and unpublished". Creating the GitHub repository and publishing v1.0.0 wait for the user's go-ahead.
- **Data copy:**
  - It runs only when `%APPDATA%\Codemander` doesn't exist, and is never repeated.
  - It skips `instance.json` and any lock files.
- **Opt-in state:** the registry and PATH entries are the source of truth for the two opt-ins. Settings reads them; it doesn't store its own copy.
- **Claude Code detection:** it checks PATH and Claude Code's standard install locations, because an app started from the Start menu can have an older PATH.
- **The `codemander` launcher:** a small windowless (GUI) exe, used by both PATH and App Paths.
- **The checksum:** published as a `SHA256SUMS` release asset.
- **Per-session hooks:** each session's hook and statusLine commands are regenerated at spawn (as today), so they point at the installed app with no migration.

- **Repository and license (user, 2026-10-30):** "private for now".
  - The GitHub repository is private.
  - The app ships with an "All rights reserved" license **(my call, follows from private)**, plus the third-party notices the bundle needs (Python, pywebview, pywinpty, xterm.js, React, the OFL fonts, etc.).
  - While the repository is private, GitHub's releases API answers 404 to anyone without access. The update check treats that like being offline: it stays silent and never errors. It starts working when the repository is made public. Until then, people receiving the installer directly update by installing the newer file over the old one.

## 14. Left to the builder

- **The tools:** the bundler and the installer tool, with versions recorded.
- **The launcher:** how the `codemander` launcher is made (a tiny exe vs. a script) so that it neither flashes a console nor waits.
- **The release:** how the checksum is published (a `SHA256SUMS` asset or in the notes).
- **Package layout:** the package and entry point names inside the bundle.
- **Tests:**
  - pytest for the data migration, the integration toggles (with a fake registry/env), the update-check logic (newer/older/equal/malformed), and Claude Code detection;
  - vitest for the update note and the Windows integration section;
  - a scripted smoke test of the built installer on this PC: install to a temp per-user location, launch, uninstall, then verify no leftovers.
