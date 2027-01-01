# Building Gyrus (bundle and installer)

```powershell
.venv\Scripts\python -m pip install -e .[dev]   # once: includes PyInstaller
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

Output (gitignored, like `build\`):
- `dist\Gyrus\`: the one-folder bundle.
- `dist\Gyrus-Setup-<version>.exe`: the per-user installer (Inno Setup 6, `packaging\gyrus.iss`).
- `dist\SHA256SUMS`: `<sha256>  Gyrus-Setup-<version>.exe`, the release asset the update check verifies.

Needs Inno Setup 6 (`ISCC.exe`, looked up in `%LOCALAPPDATA%\Programs\Inno Setup 6`, then Program Files). The
version comes from `gyrus/__init__.py`: build.ps1 stamps it into the exes' version resources
(`build\version\*.txt`, CompanyName skealeye, ProductName Gyrus) and passes it to ISCC as `/DAppVersion`.
It also regenerates `packaging\THIRD-PARTY-NOTICES.txt` (`packaging\notices.py`: the bundled Python packages and
runtime, the PyInstaller bootloader, the web UI's production npm packages and the two OFL fonts), which the
installer puts next to `LICENSE.txt` in the install folder.

## Publishing a release (`-Publish`)

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Publish
```

Builds as above, then creates the GitHub release the in-app update check reads (`gyrus/updates.py`):
- Repository: taken from `RELEASES_URL` in `gyrus/updates.py` (`skealeye/gyrus`), so the two cannot drift apart.
- Tag `v<version>` at HEAD (`--target`), title `Gyrus <version>`, a final release (not draft, not prerelease),
  marked latest. Assets: `Gyrus-Setup-<version>.exe` and `SHA256SUMS` (one line, `<sha256>  <file name>`), exactly
  the names the update check matches. Afterwards it reads the release back and fails if any of that is off.
- Notes: the commit subjects since the previous release's tag (the "record the build in BUILD.md" commits left out),
  then install notes and the SHA-256 line; written to `build\release-notes.md`. With no previous release,
  `--generate-notes`.

Checked before the build starts (so a refusal costs nothing), each with its own error:
- `gh` is on PATH and signed in to github.com (`gh auth login`).
- No uncommitted changes to tracked files, and HEAD is pushed (on an `origin` branch, after `git fetch`).
- No tag `v<version>` locally or on origin, and no release `v<version>`: there is no skip or overwrite, so bump the
  version for a new release.
- The version is newer than the latest release (the update check offers only a newer tag).
- A warning (not an error) while the repository is not public: GitHub answers the update check with 404 until it is.

Checked again before publishing: HEAD has not moved and nothing tracked changed except the two files the build
writes (`BUILD.md`, `THIRD-PARTY-NOTICES.txt`), and `SHA256SUMS` matches the installer. Commit those two files
afterwards as usual.

## Tool versions (last build)

<!-- versions:start (written by build.ps1) -->
- Gyrus: 1.0.47
- Python: 3.14.3
- PyInstaller: 6.22.3
- Node: v24.14.0, npm: 11.9.0
- Installer tool: Inno Setup 6.7.3
- Bundle size: 170.7 MB (179004398 bytes)
- Installer: Gyrus-Setup-1.0.47.exe, 56 MB (58692119 bytes), sha256 b0e08568cb83a1bcb9c280f761196ed9b8a60d377499e0830d50e8aaab79551d
- Built: 2027-01-01 12:07
<!-- versions:end -->

## Layout

| File | Subsystem | Role |
|---|---|---|
| `Gyrus.exe` | windowed | The app: window, hub, sessions. Takes an optional folder. |
| `gyrus-hook.exe` | console | Claude Code runs it for every hook and the status line (`hook <sid>`, `statusline <sid>`). |
| `gyrus-launch.exe` | windowed | Hands a folder (or nothing) to the running app, else starts `Gyrus.exe`; exits at once. |
| `_internal\` | | Python runtime, libraries, `web\dist` (UI and fonts), `assets\icons`, `winpty`, `webview\lib`, `ffmpeg\ffmpeg.exe` (screen recording). |

## ffmpeg (screen recording)

`build.ps1` bundles a pinned BtbN LGPL build of ffmpeg (`_internal\ffmpeg\ffmpeg.exe`). The zip is downloaded once
into `build\ffmpeg` and hash-checked on every build, along with FFmpeg's `COPYING.GPLv3` (the LGPLv3 build's license
supplements it); both licenses, the version and the source pointer go into `THIRD-PARTY-NOTICES.txt`. BtbN autobuilds
expire, so when the download 404s re-pin `$FfmpegUrl` and `$FfmpegSha256` at the top of `build.ps1` and
`FFMPEG_VERSION`/`FFMPEG_SOURCE` in `notices.py`.

## Startup splash

`gyrus/splash.py` shows a borderless logo window (art from `assets/splash/*.bin`, made by
`scripts/make_splash.py` from `docs/design/logo/brain-robot-full.png`: nearest-neighbor, premultiplied BGRA, four
sizes for 100/150/200/300% scaling; the panel color is the saved `windowBackground`) while the app loads.

- It is a separate process, so it paints while the main process is still importing: `python -I -S gyrus\splash.py`
  from source, `Gyrus.exe --splash` in the bundle (`entry_app.py` branches on it; one mechanism for both, no
  PyInstaller `Splash`, which would need tkinter/Tcl-Tk bundled and can't follow the theme or DPI).
- `claim_instance` runs first of all in `gyrus/__main__.py` / `entry_app.py` (the one-instance gate: whoever creates `GyrusAppMutex`
  first is the app, a launch that finds it already made hands off and waits up to 15 s for the first one's `instance.json`).
  `start_early` runs right after it. It skips the splash when that claim found the mutex already held
  (this launch is only a hand-off to the running Gyrus), for `--integration`, and when
  `GYRUS_NO_SPLASH` is set. It creates the named event `Local\GyrusSplash-<app pid>` and passes the name, the app pid,
  the version and the art folder on the command line.
- Closing: the app sets the event (`splash.close()`) when the page has loaded (pywebview `loaded`), from the
  migration message box, and in a `finally` around `main`. The child also exits when the app process ends (it waits
  on the pid) and after 20 s, so it cannot get stuck. It is `WS_EX_NOACTIVATE | TOOLWINDOW | TOPMOST`: it never takes
  the focus and has no taskbar button.
- Any failure (no art, no window, spawn error) is swallowed; the app starts the same without the splash.

## Hooks and console windows

Claude Code runs hook and status-line commands itself (through Git Bash), inside the session's hidden ConPTY
console. A console-subsystem program started there attaches to that console, so nothing opens. That is why the
session settings point at `gyrus-hook.exe` (console subsystem) from the bundle, and at `python.exe` (never
`pythonw.exe`) from source. The bridge starts the user's own status line with `CREATE_NO_WINDOW`.

## Smoke test (2026-10-30, Windows 11, v0.9.4)

Run with `APPDATA`, `USERPROFILE` and `HOME` pointed at temp folders (the real data and `~/.claude` untouched), from a
script that starts the bundle, watches every top-level window and stops only the processes it started.

- **App starts:** `Gyrus.exe <temp folder>` opened its window "Gyrus 0.9.4" (WinForms + WebView2), wrote
  `instance.json` in the temp data folder, and the hub answered a hand-off over its websocket.
- **Session:** it spawned Claude Code in the temp folder (ConPTY via the bundled `winpty`), with session settings
  whose hooks and status line run `"...\gyrus-hook.exe" hook <sid>` / `statusline <sid>`. Claude Code under an
  empty temp profile stops at its login screen, so no live hook fired; the hook path was checked like this instead:
- **Hook end to end:** `gyrus-hook.exe hook <sid>` with the recorded payload
  `tests/fixtures/hook_user_prompt_submit.json` on stdin: exit 0, no output, one spool record (non-ASCII prompt
  intact), and the status machine turns it into `working`.
- **Status line:** with a temp `~/.claude/settings.json` status line `echo user-line-ok`, `statusline <sid>` printed
  `user-line-ok` (Git Bash, `CREATE_NO_WINDOW`).
- **Inside a ConPTY** (like Claude Code's): a `cmd` script in a pseudoconsole ran the hook and the status line; the
  record landed and the status-line text came through.
- **No console flashes from hooks:** over about 20 hook/status-line starts, no console window appeared. One known
  blip that is *not* from hooks: the app's own process shows a console window for about 30 ms when it starts its
  first session (pywinpty creating a console for ConPTY). Running from source with `pythonw.exe` shows the same
  blip, so it predates the bundle (follow-up in the task report).
- **Hook start time, 5 runs each** (ms, recorded payload, `CREATE_NO_WINDOW`):

  | Program | Runs | Median |
  |---|---|---|
  | `gyrus-hook.exe`, bundle copied to a local disk (as installed) | 261, 100, 103, 101, 101 | 101 |
  | `.venv\Scripts\python.exe -m gyrus.bridge` (today) | 326, 272, 274, 274, 270 | 274 |
  | `gyrus-hook.exe`, bundle on a network share | 2140, 2045, 2043, 2047, 2043 | 2045 |

  Installed (local disk) the hook exe starts about 2.7 times faster than today. Run from the network share it is
  slow (every start loads `_internal` over SMB), so don't use a bundle on a network share for real sessions.
- **Time to window:** bundle on a local disk 0.83 to 0.89 s; source `pythonw -m gyrus` 2.57 s; bundle on a network share 8.3 s.
- **`gyrus-launch.exe`:** with the test app running it handed the folder over and opened no second app
  (exit 0); with none running it started `Gyrus.exe` beside it (exit 0 in 0.19 s) and exited.

## The installer

- Per user, no admin (`PrivilegesRequired=lowest`), into `%LOCALAPPDATA%\Programs\Gyrus`, with a Start menu
  shortcut and an Apps list entry. Two unchecked tasks: desktop shortcut and "Open in Gyrus" (`contextmenu`).
  The right-click task runs `Gyrus.exe --integration contextMenu on`, the same code as Settings. The
  `codemander` command was dropped in Codemander v1.0.2; see the next two points for how old installs are cleaned up.
- Stops with a link to Microsoft's download page when the WebView2 runtime's `pv` value is missing (HKLM 32/64-bit
  and HKCU EdgeUpdate client keys).
- `AppMutex=GyrusAppMutex` (the app holds it while it runs): Setup and the uninstaller ask to close
  Gyrus and never kill it (`CloseApplications=no`).
- Upgrade: `_internal` is replaced whole. Every install/upgrade also runs `--integration command off` (hidden,
  idempotent, a no-op when the command was never on): v1.0.0/1.0.1 installs that had it lose the user-PATH entry,
  `App Paths\gyrus.exe`, the `<install>\bin` folder (with the old stub) and the markers.
- Uninstall: `--integration contextMenu off` and `command off` before the files go (`{app}\bin` is also an UninstallDelete),
  "Also delete your Gyrus settings and saved sessions?", default No. A silent uninstall keeps the data.
- Upgrade from Codemander (v1.0.4 rename): same Inno `AppId`, so Windows replaces the Apps entry. Setup closes nothing
  itself (`AppMutex=GyrusAppMutex,CodemanderAppMutex` asks the user to close either name), then runs the old
  Codemander uninstaller silently before copying files (files, shortcuts and right-click keys go; `%APPDATA%\Codemander`
  stays). The install folder moves to `Programs\Gyrus`. The right-click and desktop-shortcut boxes start ticked if the
  old install had them. Gyrus copies the old data on its first start (`gyrus/migrate.py`). Not yet run on a real
  Codemander install: `smoke_install.ps1` does not cover the upgrade.
- Silent install for scripts: `Gyrus-Setup-x.y.z.exe /VERYSILENT /SUPPRESSMSGBOXES /TASKS=contextmenu`.

## Install smoke test

```powershell
powershell -ExecutionPolicy Bypass -File packaging\smoke_install.ps1            # the real run
powershell -ExecutionPolicy Bypass -File packaging\smoke_install.ps1 -SelfTest  # only checks its own restore code
```

It works on this PC's real HKCU, so it never "restores" anything generically:
- It refuses to run next to a real install (any key Gyrus owns, the install folder, the shortcuts, or a running
  Gyrus).
- Before installing it `reg export`s the user Environment, the `Directory\shell` and `Directory\Background\shell`
  keys, App Paths, `Software\Gyrus` and the uninstall key (it stops if an export fails; the backup folder is
  printed first) and snapshots them as JSON records. It also exports HKCU App Paths, `Software\Classes\Directory` and
  Environment and, after the run, requires those files to be byte-identical (otherwise it reports and reverts nothing).
- It installs silently to a temp `/DIR` with the right-click task, plants an old command-on state (`bin\gyrus.exe` and the App Paths key), upgrades over it and checks that no bin folder, App Paths key or PATH entry is left (also after the uninstall), checks everything, starts the installed app with
  APPDATA, LOCALAPPDATA, USERPROFILE and HOME in a temp folder, checks the mutex and window, stops only that process
  tree by PID, and uninstalls silently. Setup and the uninstaller get 120 s each, then only their PID tree is killed.
- Cleanup (always, also after an error or Ctrl+C, safe to repeat) removes only what Gyrus owns, by exact name:
  the two `shell\Gyrus` keys, `App Paths\gyrus.exe`, `Software\Gyrus`, the uninstall key, and the exact
  `<install>\bin` entry in the user PATH (value type kept). Parent keys go only if they didn't exist before and are
  empty. Anything it had to remove counts as a failure.
- Every other difference against the snapshot is reported as a failure and left alone.
- Not checked: Explorer's own per-user caches (MuiCache, UserAssist), which Windows writes for any exe that runs.

Result, 2026-10-30, Windows 11, v0.9.4 (`Gyrus-Setup-0.9.4.exe`, 14.8 MB): **passed**.
- Silent install 6.5 s; all files, `bin\gyrus.exe`, version resource (skealeye / Gyrus 0.9.4), Start menu
  shortcut, no desktop shortcut, both context-menu keys (label, icon, command), App Paths, the PATH entry, the Apps
  list entry and its icon all as expected.
- The installed app held `GyrusAppMutex` 0.3 s after start, opened "Gyrus 0.9.4", wrote its data to the
  temp APPDATA; closed by PID, the mutex was released.
- Silent uninstall 2.1 s: install folder, Start menu shortcut and `HKCU\Software\Gyrus` gone; registry and PATH
  exactly as before (PATH byte-identical, same type); an independent `reg export` before and after matched too.

Re-run with the rewritten script (removes only what Gyrus owns), 2026-10-30, rebuilt installer sha256
`ab1d566a...`: **passed**. `-SelfTest` passed first; the run's install took 6.5 s and uninstall 2.0 s, and cleanup had
nothing to remove. Separate `reg export`s of HKCU Environment, `Software\Classes\Directory` and App Paths taken
just before and after the run are byte-identical.
