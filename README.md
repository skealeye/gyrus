# Gyrus

Gyrus is a Windows hub for your Claude Code terminals: one window with a tile per session,
live status from Claude Code's hooks, and quick ways to start sessions in any folder.

User guide: [docs/Gyrus-User-Guide.pdf](docs/Gyrus-User-Guide.pdf) (regenerate with `python docs/guide/build_guide.py`).

## Install

Build the installer (`packaging/BUILD.md`) and run `dist\Gyrus-Setup-<version>.exe`. See `packaging/RELEASE.md`
for publishing later.

## Run from source

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e .[dev]
npm --prefix web install
npm --prefix web run build
Gyrus.bat
```

`Gyrus.bat` starts the app with no window (pythonw). If Gyrus is already running it just brings its
window to the front. Your data is kept in `%APPDATA%\Gyrus`.

While it loads (a few seconds from source) a splash with the logo is shown; see "Startup splash" in
`packaging/BUILD.md`. `GYRUS_NO_SPLASH=1` turns it off.

## Tests

```powershell
.venv\Scripts\python -m pytest -q
npm --prefix web test -- --run
```
