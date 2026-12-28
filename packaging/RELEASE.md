# Releasing Gyrus (steps for later; nothing here has been done)

Nothing is published yet. These are the steps for when you decide to.

## 1. Build

1. Bump the version in `gyrus/__init__.py`, `pyproject.toml`, `web/package.json`, the top two `"version"`
   entries of `web/package-lock.json`, `web/src/version.ts` and `tests/test_app.py`.
2. Run the tests: `.venv\Scripts\python -m pytest -q` and `npm --prefix web test -- --run`.
3. `powershell -ExecutionPolicy Bypass -File packaging\build.ps1` (see `BUILD.md`).
   It writes `dist\Gyrus-Setup-<version>.exe` and `dist\SHA256SUMS`.
4. Check the installer: `powershell -ExecutionPolicy Bypass -File packaging\smoke_install.ps1`.

## 2. Create the repository (once)

1. On GitHub, create the **private** repository `skealeye/gyrus` (the old name was `skealeye/codemander`; nothing was ever
   published there).
2. `git remote add origin https://github.com/skealeye/gyrus.git`, then push the branch (`git push -u origin master`).
3. The in-app update check reads `https://api.github.com/repos/skealeye/gyrus/releases/latest`. GitHub
   answers that only for a **public** repository, so the update note works only once you make the repository
   public (Settings, General, Danger Zone, Change visibility). Until then the check finds nothing and stays quiet.

## 3. Publish a release

`packaging\build.ps1 -Publish` does all of this (see `BUILD.md`). By hand:

1. Tag the commit: `git tag v<version>` and `git push origin v<version>`.
2. On GitHub, Releases, Draft a new release, choose the tag `v<version>`.
3. Upload two files from `dist\`: `Gyrus-Setup-<version>.exe` and `SHA256SUMS`. The app checks the
   installer's SHA-256 against `SHA256SUMS` before offering it, so both must be there, with the exact file name.
4. Paste release notes (template below) and publish.

### Release notes template

```
## Gyrus <version>

What is new
- ...

Install
Download Gyrus-Setup-<version>.exe and run it. It installs for your user only (no admin). The right-click
"Open in Gyrus" entry is an optional box; you can change it later in Settings.

Windows may show "Windows protected your PC" (SmartScreen), because the installer is not code-signed.
Click "More info", then "Run anyway".

Requires Windows 10 or 11 with the Microsoft Edge WebView2 runtime (already on Windows 11) and Claude Code.

SHA-256: <paste the line from SHA256SUMS>
```

## 4. Apply a new logo

1. Draw or replace the logo PNG (`docs\design\logo\brain-robot-logo.png` is the current one; `scripts\compose_logo.py`
   made the retired Codemander head).
2. Make the icons: `.venv\Scripts\python scripts\make_icons.py docs\design\logo\brain-robot-logo.png assets\icons --web web\public`
3. Rebuild (step 1.3). `build.ps1` picks the icons up from `assets\icons`.

## 5. People upgrading from Codemander (or Mainframe)

Gyrus is Codemander renamed (v1.0.4). Nothing was ever published as Codemander, so this matters only for local installs.

- **Installer:** same Inno `AppId` as Codemander, so Windows replaces the Apps entry instead of adding a second one.
  Setup runs the old Codemander uninstaller silently, then installs into `%LOCALAPPDATA%\Programs\Gyrus`. A running old
  copy must be closed first (Setup asks). Not tested on a real Codemander install yet.
- **Data:** on its first start Gyrus copies `%APPDATA%\Codemander` (else `%APPDATA%\Mainframe`) into `%APPDATA%\Gyrus`
  and never deletes or changes the old folder (it only adds `MOVED-TO-GYRUS.txt`). If an old copy is still running,
  Gyrus tells the user to close it and exits; the next start retries.
- **Right-click menu:** "Open in Codemander" is replaced by "Open in Gyrus" (the old keys are removed, the new ones
  are on if the old ones were).
- **In-app updates:** a Codemander install looks for `Codemander-Setup-*.exe` in `skealeye/codemander`, so it will not
  find a Gyrus release. Those users download `Gyrus-Setup-<version>.exe` by hand once. From then on updates work.
