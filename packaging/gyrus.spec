# PyInstaller spec: one-folder Gyrus bundle with three exes sharing one _internal folder.
#   Gyrus.exe         windowed, the app (pywebview/WebView2 + hub + ConPTY sessions); `Gyrus.exe --splash` is
#                     the startup splash it starts as its own child (gyrus/splash.py)
#   gyrus-hook.exe    console, run by Claude Code for hooks and the status line (fast start: small analysis)
#   gyrus-launch.exe  windowed, hands a folder to the running app or starts Gyrus.exe, then exits
# Build with packaging/build.ps1 (it builds web/dist first). Output: dist/Gyrus/.

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).absolute().parent  # never resolve(): mapped drives can be network shares
PACK = ROOT / "packaging"
ICON = str(ROOT / "assets" / "icons" / "gyrus.ico")
WEB_DIST = ROOT / "web" / "dist"
if not (WEB_DIST / "index.html").is_file():
    raise SystemExit(f"{WEB_DIST} has no index.html: run npm --prefix web run build first")

# ffmpeg.exe for screen recording: build.ps1 downloads and verifies it into build\ffmpeg first.
FFMPEG = ROOT / "build" / "ffmpeg" / "ffmpeg.exe"
if not FFMPEG.is_file():
    raise SystemExit(f"{FFMPEG} is missing: build with packaging/build.ps1, which downloads it")

# GUI toolkits pywebview can pick on other platforms, and build-only packages: never needed on Windows here.
EXCLUDES = ["tkinter", "PIL", "pytest", "setuptools", "pip", "webview.platforms.qt", "webview.platforms.gtk",
            "webview.platforms.cef", "webview.platforms.cocoa", "webview.platforms.android", "PyQt5", "PyQt6",
            "PySide2", "PySide6", "gi", "cefpython3"]


def winpty_files():
    # pywinpty loads conpty.dll / OpenConsole.exe / winpty.dll and winpty-agent.exe from its own folder
    import winpty
    pkg = Path(winpty.__file__).absolute().parent
    return [(str(f), "winpty") for f in pkg.iterdir() if f.suffix.lower() in (".dll", ".exe")]


app_a = Analysis(
    [str(PACK / "entry_app.py")],
    pathex=[str(ROOT)],
    binaries=collect_dynamic_libs("webview") + winpty_files() + [(str(FFMPEG), "ffmpeg")],
    datas=[(str(WEB_DIST), "web/dist"), (str(ROOT / "assets" / "icons"), "assets/icons"),
          (str(ROOT / "assets" / "splash"), "assets/splash")]
          + collect_data_files("webview"),
    hiddenimports=(["webview.platforms.winforms", "webview.platforms.edgechromium", "webview.platforms.win32",
                    "clr", "clr_loader", "pythonnet", "winpty", "winpty.ptyprocess"]
                   + collect_submodules("websockets") + collect_submodules("gyrus")),
    excludes=EXCLUDES,
    noarchive=False,
)
hook_a = Analysis(
    [str(PACK / "entry_hook.py")],
    pathex=[str(ROOT)],
    hiddenimports=["gyrus.bridge", "gyrus.bridge.settings", "gyrus.app"],
    excludes=EXCLUDES + ["webview", "clr", "pythonnet", "clr_loader", "winpty", "websockets"],
)
launch_a = Analysis(
    [str(PACK / "entry_launch.py")],
    pathex=[str(ROOT)],
    hiddenimports=["gyrus.launch", "gyrus.instance"] + collect_submodules("websockets.sync"),
    excludes=EXCLUDES + ["webview", "clr", "pythonnet", "clr_loader", "winpty"],
)


# Version resources (CompanyName, ProductName, FileVersion): build.ps1 writes build\version\<name>.txt first.
VERSION_DIR = ROOT / "build" / "version"


def exe(a, name, console):
    version = VERSION_DIR / f"{name}.txt"
    if not version.is_file():
        raise SystemExit(f"{version} is missing: build with packaging/build.ps1, which writes it")
    return EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name=name, icon=ICON, console=console,
               upx=False, debug=False, strip=False, version=str(version))


app_exe = exe(app_a, "Gyrus", console=False)
hook_exe = exe(hook_a, "gyrus-hook", console=True)
launch_exe = exe(launch_a, "gyrus-launch", console=False)

coll = COLLECT(
    app_exe, hook_exe, launch_exe,
    app_a.binaries, app_a.datas, hook_a.binaries, hook_a.datas, launch_a.binaries, launch_a.datas,
    name="Gyrus", upx=False, strip=False,
)
