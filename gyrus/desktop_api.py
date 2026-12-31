"""Methods the web UI can call through window.pywebview.api."""

import base64
import ctypes
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import webbrowser
from pathlib import Path

import webview

from gyrus.capture.shot import take_screenshot
from gyrus.claude_detect import locate_claude
from gyrus.frozen import is_frozen
from gyrus.integration import Integration, WinReg, default_env
from gyrus.layouts import LayoutStore
from gyrus.projects import SWATCHES
from gyrus.sessions import CLOSE_CHOICES
from gyrus import wt_schemes


_SEPS = "\\/"
CLOSE_FALLBACK_SECONDS = 3  # the page must answer a close request within this, or the window closes anyway


FLASHW_TRAY = 0x2
FLASHW_TIMERNOFG = 0xC  # keep flashing until the window comes to the foreground


class _FlashInfo(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("hwnd", ctypes.c_void_p), ("dwFlags", ctypes.c_uint),
                ("uCount", ctypes.c_uint), ("dwTimeout", ctypes.c_uint)]


def _window_handle(window) -> int:
    """The pywebview (WinForms) window's hwnd."""
    return int(window.native.Handle.ToInt64())


def _spawn_daemon(fn) -> None:
    threading.Thread(target=fn, daemon=True).start()


def _launch_detached(args) -> None:
    """Start a program and don't wait for it (no shell). A string is passed to Windows as the command line as is."""
    subprocess.Popen(args, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


_CHROME_APP_PATHS = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"


def find_chrome(env=None, exists=os.path.isfile, registry=None) -> str | None:
    """chrome.exe from the usual install folders, else the App Paths registry key; None when Chrome isn't installed."""
    env = os.environ if env is None else env
    rel = os.path.join("Google", "Chrome", "Application", "chrome.exe")
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = env.get(var)
        if base and exists(os.path.join(base, rel)):
            return os.path.join(base, rel)
    for path in (registry or _chrome_from_registry)():
        if path and exists(path):
            return path
    return None


def _chrome_from_registry() -> list[str]:
    try:
        import winreg
    except ImportError:
        return []
    found = []
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, _CHROME_APP_PATHS) as key:
                found.append(str(winreg.QueryValue(key, None)).strip('"'))
        except OSError:
            pass
    return found


_LINE_SUFFIX = re.compile(r"(?::\d+){1,2}$")


def _link_path(target: str, cwd: str | None) -> str | None:
    """The existing file or folder a clicked link names (file:// URL or path, maybe with :line[:col]), else None."""
    if re.match(r"file:", target, re.IGNORECASE):
        parsed = urllib.parse.urlparse(target)
        path = urllib.parse.unquote(parsed.path)
        if parsed.netloc and parsed.netloc.lower() != "localhost":
            path = "//" + parsed.netloc + path  # file://server/share/x: a UNC path
        elif re.match(r"/[A-Za-z]:", path):
            path = path[1:]  # file:///C:/x
    elif re.match(r"[A-Za-z][A-Za-z0-9+.-]+:(?![\\/])", target) or re.match(r"[A-Za-z][A-Za-z0-9+.-]+://", target):
        return None  # another scheme (javascript:, mailto:, ftp://...); "C:\..." and "C:/..." are paths
    else:
        path = target
    candidates = [path]
    stripped = _LINE_SUFFIX.sub("", path)
    if stripped != path and len(stripped) > 2:
        candidates.append(stripped)
    for p in candidates:
        p = os.path.expanduser(p)
        if not os.path.isabs(p):
            if not cwd:
                continue
            p = os.path.join(cwd, p)
        p = os.path.normpath(p)  # also turns / into \ on Windows; never resolve(): mapped drives can be network shares
        if os.path.exists(p):
            return p
    return None


def _folder_dialog():
    # pywebview 6 moved the constant to webview.FileDialog.FOLDER.
    file_dialog = getattr(webview, "FileDialog", None)
    return file_dialog.FOLDER if file_dialog is not None else webview.FOLDER_DIALOG


class DesktopApi:
    # Underscore names are hidden from JS: pywebview would otherwise introspect the Window object.
    def __init__(self, window=None, folder_dialog=None, recent=None, default_root=None, home=None,
                 projects=None, startfile=None, layouts=None, sessions=None, settings=None, timer_factory=None, spawn=None, wt_paths=None,
                 user32=None, hwnd=None, platform=None, claude_finder=None, open_url=None, integration=None, frozen=None, updater=None,
                 recorder=None, screenshot=None, launch=None, chrome_finder=None):
        self._window = window
        self._folder_dialog = folder_dialog
        self._recent = recent
        self._projects = projects
        self._startfile = startfile
        self._layouts = layouts
        self._sessions = sessions
        self._settings = settings
        self._timer_factory = timer_factory or threading.Timer
        self._spawn = spawn or _spawn_daemon
        self._wt_paths = wt_paths or wt_schemes.default_paths
        self._user32 = user32
        self._hwnd = hwnd or _window_handle
        self._platform = platform or sys.platform
        self._claude_finder = claude_finder or locate_claude
        self._open_url = open_url or webbrowser.open
        self._integration = integration  # a factory returning an Integration; tests inject a fake
        self._frozen = frozen
        self._updater = updater  # gyrus.updates.Updater; None = no update check
        self._recorder = recorder  # gyrus.capture.recorder.Recorder; None = recording unavailable
        self._screenshot = screenshot or take_screenshot
        self._launch = launch or _launch_detached  # starts Chrome / Explorer; tests inject a recorder
        self._chrome_finder = chrome_finder or find_chrome
        self._rec_lock = threading.Lock()  # orders the page's recording state: a start can't overwrite a finish
        self._quitting = False
        self._timer = None
        self._default_root = default_root
        self._home = home if home is not None else os.path.expanduser("~")

    def _bind(self, window) -> None:
        self._window = window

    DROP_SINK_ID = "gyrus-drop-sink"  # web/src/fileDrop.ts SINK_ID

    def watch_drops(self) -> None:
        """Have pywebview report dropped files with their real paths (the page only sees names). Called once the
        page has loaded (again after a reload: the new page gets a new sink).

        The listener sits on an empty hidden element, not the document: pywebview serializes the whole event it
        forwards, and a drop's target/currentTarget would drag in the entire DOM (every node, every property),
        which took long enough to see after each drop. The page re-dispatches the drop's files to the sink
        (fileDrop.ts forwardDrop), so only one empty div gets serialized."""
        sink = self._window.dom.create_element(f'<div id="{self.DROP_SINK_ID}" hidden></div>')
        sink.on("drop", self._on_drop)

    def _on_drop(self, event) -> None:
        """Always answers, an empty list included: then the page saves path-less files (browser images) at once
        instead of waiting out its fallback timer."""
        try:
            files = event.get("dataTransfer", {}).get("files", [])
            paths = [f["pywebviewFullPath"] for f in files if f.get("pywebviewFullPath")]
            self._window.evaluate_js(f"window.__gyrusDropped && window.__gyrusDropped({json.dumps(paths)})")
        except Exception:  # a drop that can't be read: the page's fallback timer takes over
            pass

    def save_dropped(self, name: str, b64: str) -> str | None:
        """A dropped file that has no path (image data dragged in from a browser): keep its bytes in a temp file
        under the data folder and return that path, to be typed into the session."""
        try:
            data = base64.b64decode(b64, validate=True)
            folder = Path(tempfile.gettempdir()) / "gyrus-dropped"
            folder.mkdir(parents=True, exist_ok=True)
            safe = re.sub(r"[^\w.\- ]", "_", os.path.basename(str(name))) or "file"
            path = folder / f"{secrets.token_hex(4)}-{safe}"
            path.write_bytes(data)
            return str(path)
        except Exception:
            return None

    def _emit(self, fn: str, *args) -> None:
        """Call window.<fn>(args) if the page defined it. Never raises (the window may be closing)."""
        try:
            call = ", ".join(json.dumps(a) for a in args)
            self._window.evaluate_js(f"window.{fn} && window.{fn}({call})")
        except Exception:
            pass

    def capture_screenshot(self, sid: str) -> None:
        """Let the user pick an area and save a PNG. Returns at once; the result goes to the page as
        window.__gyrusCaptured(sid, path), or __gyrusCaptureError(sid, msg). A cancelled pick sends nothing."""
        def work():
            try:
                path = self._screenshot()
            except Exception:
                self._emit("__gyrusCaptureError", sid, "Screenshot failed")
                return
            if path:
                self._emit("__gyrusCaptured", sid, path)
        self._spawn(work)

    def start_recording(self, sid: str) -> dict:
        """Start the recording flow and return {"ok": True, "error": None} at once, meaning only "flow started":
        the area selection blocks, so it runs on a worker. The outcome reaches the page as window.__gyrusRecording(sid)
        when ffmpeg runs, or __gyrusCaptureError(sid, msg) (__gyrusRecording(null) when the pick is cancelled). When the recording
        ends, in any way, window.__gyrusRecording(null), then __gyrusCaptured(sid, path) or __gyrusCaptureError."""
        def on_done(done_sid, path, error):
            with self._rec_lock:
                self._emit("__gyrusRecording", None)
            if path:
                self._emit("__gyrusCaptured", done_sid, path)
            elif error:
                self._emit("__gyrusCaptureError", done_sid, error)

        def work():
            try:
                result = self._recorder.start(sid, on_done)
            except Exception:
                result = {"ok": False, "error": "Recording failed"}
            if result.get("ok"):
                with self._rec_lock:
                    if self._recorder.sid == sid:  # not already finished (on_done clears the state first)
                        self._emit("__gyrusRecording", sid)
                return
            error = result.get("error")
            if error == "cancelled":  # no toast; but the page is waiting on this pick, so say it is over
                with self._rec_lock:
                    self._emit("__gyrusRecording", None)
                return
            messages = {"busy": "Recording in another session", "no-ffmpeg": "Recording needs ffmpeg"}
            self._emit("__gyrusCaptureError", sid, messages.get(error, error or "Recording failed"))

        if self._recorder is None:
            self._emit("__gyrusCaptureError", sid, "Recording needs ffmpeg")
            return {"ok": True, "error": None}
        self._spawn(work)
        return {"ok": True, "error": None}

    def stop_recording(self) -> None:
        if self._recorder is not None:
            self._recorder.stop()

    def cancel_recording(self, sid: str) -> None:
        """Discard sid's recording (or its pending area pick). A cancel does not call on_done, so tell the page."""
        if self._recorder is None:
            return
        self._recorder.cancel(sid)
        with self._rec_lock:
            if self._recorder.sid is None:
                self._emit("__gyrusRecording", None)

    def shutdown_capture(self) -> None:
        """App exit: end any recording so ffmpeg and the stop bar don't outlive the window."""
        try:
            sid = self._recorder.sid if self._recorder is not None else None
            if sid is not None:
                self._recorder.cancel(sid)
        except Exception:
            pass

    def capture_status(self) -> dict:
        """{"ffmpeg": whether recording is possible, "recording": the recording session's id or None}."""
        r = self._recorder
        return {"ffmpeg": r is not None and r._ffmpeg is not None, "recording": r.sid if r is not None else None}

    def pick_folder(self) -> str | None:
        kind = self._folder_dialog if self._folder_dialog is not None else _folder_dialog()
        result = self._window.create_file_dialog(kind)
        return str(result[0]) if result else None

    def flash_taskbar(self) -> bool:
        """Flash Gyrus's taskbar button until the window is brought forward. Windows only; never raises."""
        try:
            if self._window is None or not self._platform.startswith("win"):
                return False
            hwnd = self._hwnd(self._window)
            if not hwnd:
                return False
            user32 = self._user32 if self._user32 is not None else ctypes.windll.user32
            info = _FlashInfo(ctypes.sizeof(_FlashInfo), hwnd, FLASHW_TRAY | FLASHW_TIMERNOFG, 0, 0)
            user32.FlashWindowEx(ctypes.pointer(info))
            return True
        except Exception:
            return False

    def claude_status(self) -> dict:
        """Whether Claude Code can be found right now: {found, path}. Looks afresh each call (Check again)."""
        try:
            found = self._claude_finder()
        except Exception:
            found = None
        return {"found": found is not None, "path": str(found) if found else None}

    def open_external(self, url: str) -> bool:
        """Open an https link in the default browser (anything else is refused)."""
        if not isinstance(url, str) or not url.startswith("https://"):
            return False
        try:
            self._open_url(url)
        except Exception:
            return False
        return True

    def link_info(self, target: str, cwd: str | None = None) -> dict:
        """What a clicked terminal link is, for its menu: {"kind": "url" | "file" | "folder" | "missing", "path": ...}.
        "path" is the resolved file or folder (None for a URL or a missing path); other schemes are "missing"."""
        if not isinstance(target, str) or not target.strip():
            return {"kind": "missing", "path": None}
        target = target.strip()
        if re.match(r"https?://", target, re.IGNORECASE):
            return {"kind": "url", "path": None}
        path = _link_path(target, cwd if isinstance(cwd, str) else None)
        if path is None:
            return {"kind": "missing", "path": None}
        return {"kind": "folder" if os.path.isdir(path) else "file", "path": path}

    def open_link(self, target: str, cwd: str | None = None, action: str | None = None) -> bool:
        """A link clicked in a terminal. An http(s) URL opens in Chrome (else the default browser) for any action but
        "reveal". A file:// URL or a path: action "open" opens a file with its default app and a folder in Explorer;
        "reveal" opens the containing folder in Explorer with the file or folder selected; None (the default, the
        original behaviour) opens a folder as itself and reveals a file. Other schemes, unknown actions and paths
        that don't exist are refused (False)."""
        if action not in (None, "open", "reveal"):
            return False
        if not isinstance(target, str) or not target.strip():
            return False
        target = target.strip()
        if re.match(r"https?://", target, re.IGNORECASE):
            return False if action == "reveal" else self._open_in_chrome(target)
        path = _link_path(target, cwd if isinstance(cwd, str) else None)
        if path is None:
            return False
        is_dir = os.path.isdir(path)
        if action is None:
            action = "open" if is_dir else "reveal"
        try:
            if action == "open":
                (self._startfile or os.startfile)(path)
            elif os.path.dirname(path) == path:
                (self._startfile or os.startfile)(path)  # a drive root has no folder to show it in
            else:
                self._launch(f'explorer /select,"{path}"')  # normpath dropped any trailing slash
        except OSError:
            return False
        return True

    def _open_in_chrome(self, url: str) -> bool:
        try:
            chrome = self._chrome_finder()
        except Exception:
            chrome = None
        try:
            if chrome:
                self._launch([chrome, url])
            else:
                self._open_url(url)
        except Exception:
            return False
        return True

    def recent_folders(self) -> list[str]:
        return self._recent.load() if self._recent is not None else []

    def start_folder(self) -> str:
        """Where the folder picker opens: the fixed folder from Settings if it exists, else the last used folder's parent."""
        fixed = self.settings().get("newSessionFolder")
        if isinstance(fixed, str) and fixed and os.path.isdir(fixed):
            return fixed
        recent = self.recent_folders()
        if recent:
            return os.path.dirname(recent[0].rstrip(_SEPS)) or recent[0]
        return self._default_root if self._default_root and os.path.isdir(self._default_root) else self._home

    def list_dir(self, path: str | None) -> dict:
        """Subfolders of path (None = the drives). Never resolve(): mapped drives can be network shares."""
        if path is None:
            drives = [{"name": d, "path": d} for d in os.listdrives()]
            return {"path": None, "parent": None, "dirs": drives, "error": None}
        parent = os.path.dirname(path.rstrip(_SEPS))
        parent = parent if parent and os.path.normcase(parent.rstrip(_SEPS)) != os.path.normcase(path.rstrip(_SEPS)) else None
        hidden = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
        try:
            dirs = []
            with os.scandir(path) as it:
                for e in it:
                    if e.name.startswith("$") or not e.is_dir():
                        continue
                    try:
                        if e.stat().st_file_attributes & hidden:
                            continue
                    except OSError:
                        continue
                    dirs.append({"name": e.name, "path": e.path})
        except OSError as e:
            return {"path": path, "parent": parent, "dirs": [], "error": str(e) or "Can't open this folder"}
        dirs.sort(key=lambda d: d["name"].lower())
        return {"path": path, "parent": parent, "dirs": dirs, "error": None}

    def projects(self) -> dict:
        return self._projects.all() if self._projects is not None else {}

    def set_project_name(self, folder: str, name: str | None) -> dict:
        """Save (or with None/blank, clear) the folder's custom base name."""
        if self._projects is not None:
            try:
                self._projects.set_name(folder, name.strip()[:40] if isinstance(name, str) else None)
            except OSError:
                pass  # file temporarily unreadable: the save was aborted, nothing was lost
        return self.projects()

    def set_project_color(self, folder: str, color: str | None) -> dict:
        """Save a swatch color for the folder (None clears it). Unknown colors are ignored."""
        if self._projects is not None and (color is None or color in SWATCHES):
            try:
                self._projects.set_color(folder, color)
            except OSError:
                pass
        return self.projects()

    def layouts(self) -> dict:
        """The saved layout state, or {"unreadable": True} when the file exists but can't be read right now: the UI
        then retries and doesn't save, so a passing lock never costs the user their layouts."""
        try:
            return (self._layouts or LayoutStore(os.devnull)).load()
        except OSError:
            return {"unreadable": True}

    def save_layouts(self, state: dict) -> dict:
        """Validate and save the layout state; returns what is stored (the old state if the write failed)."""
        if self._layouts is None:
            return self.layouts()
        try:
            return self._layouts.save(state)
        except OSError:
            return self.layouts()

    def open_folder(self, folder: str) -> bool:
        if not isinstance(folder, str) or not os.path.isdir(folder):
            return False
        try:
            (self._startfile or os.startfile)(folder)
        except OSError:
            return False
        return True

    def restore_state(self) -> dict:
        """{"sessions": [...]} from the last run, or {"unreadable": True} when the file can't be read right now."""
        if self._sessions is None:
            return {"sessions": []}
        try:
            return self._sessions.load()
        except OSError:
            return {"unreadable": True}

    def settings(self) -> dict:
        """The stored settings, or {"unreadable": True} when the file can't be read or parsed: the UI then keeps its
        defaults and doesn't save over it."""
        if self._settings is None:
            return {}
        try:
            data, corrupt = self._settings._read()
        except OSError:
            return {"unreadable": True}
        return {"unreadable": True} if corrupt else data

    def update_settings(self, patch: dict) -> dict:
        """Merge patch into the settings (None deletes a key); returns what is stored, or {"unreadable": True}
        without writing when the file can't be read or parsed."""
        if self._settings is None or not isinstance(patch, dict):
            return self.settings()
        # updateFound* is the updater's own record of the release to install: the page can't write it.
        patch = {k: v for k, v in patch.items() if not (isinstance(k, str) and k.startswith("updateFound"))}
        if not patch:
            return self.settings()
        try:
            return self._settings.update(patch)
        except OSError:
            return self.settings()

    def wt_schemes(self) -> list[dict]:
        """Windows Terminal's built-in color schemes plus the user's own from its settings.json (the user's win by name)."""
        try:
            return wt_schemes.all_schemes(self._wt_paths())
        except Exception:
            return []

    def _integration_obj(self):
        """The Integration to use, or None when running from source (it only exists in the installed app)."""
        frozen = self._frozen if self._frozen is not None else is_frozen()
        if not frozen:
            return None
        if self._integration is not None:
            return self._integration()
        return Integration(WinReg(), default_env())

    def integration_state(self) -> dict:
        """Settings > Windows integration: {available, contextMenu}. Not available from source."""
        try:
            integ = self._integration_obj()
            if integ is None:
                return {"available": False, "contextMenu": False}
            return {"available": True, **integ.state()}
        except Exception:
            return {"available": False, "contextMenu": False}

    def set_integration(self, name: str, on: bool) -> dict:
        """Turn "contextMenu" on or off (the installed app only; "command" was dropped and is ignored); returns integration_state()."""
        integ = self._integration_obj()
        if integ is not None and name == "contextMenu":
            try:
                integ.context_menu(bool(on))
            except Exception:
                pass
        return self.integration_state()

    def update_supported(self) -> bool:
        """Settings > Updates: False when running from source (the switch is then disabled)."""
        return bool(self._updater and self._updater.supported())

    def check_update(self, force: bool = False) -> dict:
        """The daily update check (force=True is Check now). {status: off|skipped|available|current|silent|error, ...}.
        Called by the page after it loads, on a pywebview worker thread, so the request never delays startup."""
        if self._updater is None:
            return {"status": "off"}
        try:
            return self._updater.check(bool(force))
        except Exception:
            return {"status": "error" if force else "silent"}

    def dismiss_update(self, version: str) -> None:
        """Later: hide the note until a newer version than this one."""
        if self._updater is not None:
            self._updater.dismiss(version)

    def install_update(self) -> dict:
        """Update: download and verify, then quit through the normal close flow (the close dialog's keep/close-all
        choice applies). quit() starts the helper that installs silently once Gyrus has exited and then reopens it.
        {ok: False, message} when the download didn't check out."""
        if self._updater is None:
            return {"ok": False, "message": "Updates come from git when running from source"}
        result = self._updater.install()
        if result.get("ok"):
            self.on_closing()
        return result

    def close_cancelled(self) -> None:
        """The page's close dialog was cancelled: Gyrus stays open, so the pending update is dropped."""
        if self._updater is not None:
            try:
                self._updater.cancel()
            except Exception:
                pass

    def close_prefs(self) -> str:
        v = self.settings().get("onClose")
        return v if v in CLOSE_CHOICES else "ask"

    def set_close_prefs(self, v: str) -> str:
        """Save what closing the window does ("ask", "keep" or "close"); unknown values are ignored."""
        if v in CLOSE_CHOICES:
            self.update_settings({"onClose": v})
        return self.close_prefs()

    def on_closing(self) -> bool:
        """window.events.closing handler: let the close through only once quit() ran; otherwise ask the page.
        Runs on the UI thread, so it must not block: evaluate_js waits on that same thread, hence the worker thread.
        The page must call close_ack on every __gyrusClose call (a repeat close re-asks it, and re-arms the
        fallback, which only a fresh close_ack cancels)."""
        if self._quitting:
            return True
        self._cancel_timer()
        # If the page never answers (not loaded, crashed), don't leave the user with an unclosable window.
        self._timer = self._timer_factory(CLOSE_FALLBACK_SECONDS, self.quit)
        self._timer.daemon = True
        self._timer.start()
        self._spawn(self._ask_page)
        return False

    def on_restored(self) -> None:
        """window.events.restored / maximized handler: the window is back from minimized, so tell the page to redraw
        its terminals' glyphs (Chromium can drop canvas contents while the window is hidden). Off the UI thread."""
        self._spawn(lambda: self._emit("__gyrusRestored"))

    def _ask_page(self) -> None:
        try:
            self._window.evaluate_js("window.__gyrusClose && window.__gyrusClose()")
        except Exception:
            pass  # the fallback timer closes the window

    def close_ack(self) -> None:
        """The page took over the close (dialog shown, or skipped); it will call quit() itself."""
        self._cancel_timer()

    def quit(self) -> None:
        self._quitting = True
        self._cancel_timer()
        if self._updater is not None:  # the close is confirmed: a pending update's helper starts now
            try:
                self._updater.start_pending()
            except Exception:
                pass
        self._window.destroy()

    def _cancel_timer(self) -> None:
        timer, self._timer = self._timer, None
        if timer is not None:
            timer.cancel()
