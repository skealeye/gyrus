"""python -m gyrus [folder] — open the Gyrus window with one Claude session in folder."""

import sys

from gyrus import app, preload, splash  # light (stdlib only): claimed, splashed and warmed up before the heavy imports below

if __name__ == "__main__":  # python -m gyrus (the bundle's entry_app.py does the same for Gyrus.exe)
    app.claim_instance(sys.argv)  # first: the one-instance gate, so two quick launches can't both be first
    splash.start_early(sys.argv)
    preload.start(sys.argv)  # pywebview's WinForms backend loads on a thread while the imports below run

import asyncio
import atexit
import os
import secrets
import threading
import time
from functools import partial
from pathlib import Path
from urllib.parse import urlencode

import webview

from gyrus import __version__
from gyrus.app import APP_ID, APP_NAME, LEGACY_APP_IDS, appdata_root, claim_instance, data_dir, set_taskbar_identity
from gyrus.capture.core import capture_dir, find_ffmpeg, prune_captures
from gyrus.capture.recorder import Recorder
from gyrus.frozen import _data_root, icon_path, is_frozen, web_dist
from gyrus.instance import (clear_instance, front_window, hand_off_to, hand_off_when_ready, live_instance, read_instance,
                            write_instance)
from gyrus.bridge.settings import prune_session_settings, remove_session_settings
from gyrus.desktop_api import DesktopApi
from gyrus.layouts import LayoutStore
from gyrus.migrate import migrate_at_startup
from gyrus.projects import ProjectStore
from gyrus.recent import RecentFolders
from gyrus.launcher import claude_argv, session_env
from gyrus.server.hub import Hub
from gyrus.sessions import AppPrefs, RanLog, SessionStore
from gyrus.settings import SettingsStore, startup_window_background
from gyrus.spool import rotate_spool
from gyrus.updates import Updater, make_http_get
from gyrus.usage import LimitsStore

WEB_INDEX = web_dist() / "index.html"  # web/dist from source, _internal\web\dist in the bundle
# window and taskbar icon (scripts/make_icons.py); pywebview's WinForms backend loads it as the form icon
ICON = icon_path()
_mutex = 0  # the installer's AppMutex handle, held until the process ends


def main() -> int:
    try:
        return _main()
    finally:
        splash.close()  # whichever way the app ends (or never got a window): the splash never outlives it


def _main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--integration":  # the installer's call: no window, no hub
        from gyrus.integration import cli
        return cli(sys.argv[2:])
    explicit = len(sys.argv) > 1
    folder = str(Path(sys.argv[1]).absolute()) if explicit else os.getcwd()
    if not migrate_at_startup([appdata_root() / n for n in LEGACY_APP_IDS], appdata_root() / APP_ID):  # before any store
        return 0  # Codemander or Mainframe is still open: told the user
    app.setup_logging()
    instance_file = data_dir() / "instance.json"
    # The app mutex is the gate (already claimed by the entry point; a run that skipped it claims it here): whoever
    # made it first is the app, everyone else hands off. instance.json only says where the first one listens.
    global _mutex
    _mutex, held = claim_instance() or (0, False)
    hand = lambda info: hand_off_to(info, folder if explicit else None)  # noqa: E731
    if held:  # another Gyrus is running, or still starting (it writes instance.json once its hub listens)
        if hand_off_when_ready(lambda: read_instance(instance_file), hand):
            return 0  # the running Gyrus has it
        sole = False  # nobody live answered in time: start as the app after all, but the holder may still be using the spool
    else:  # no other Gyrus holds the mutex; a live one without it (or with the mutex unavailable) still gets the hand-off
        running = live_instance(instance_file)  # a file a crash left behind is no instance
        if running is not None and hand(running):
            return 0
        sole = running is None
    # Sole instance now: nothing else appends to the spool but orphaned hooks (they hold its lock while they do).
    if sole:
        rotate_spool(data_dir())
    prune_session_settings(data_dir())
    token = secrets.token_hex(32)
    recent = RecentFolders(data_dir() / "recent.json")
    projects = ProjectStore(data_dir() / "projects.json")  # shared: the hub saves remote, the API name/color
    sessions = SessionStore(data_dir() / "sessions.json")  # one instance (one lock) for the hub and the API
    window = None
    ffmpeg = find_ffmpeg(is_frozen(), _data_root())
    ffmpeg_dir = ffmpeg.parent if ffmpeg is not None and is_frozen() else None  # a dev ffmpeg is already on PATH
    threading.Thread(target=lambda: prune_captures(capture_dir(), time.time()), daemon=True).start()
    hub = Hub(partial(claude_argv, home=data_dir()), token, env=session_env(dict(os.environ), ffmpeg_dir),
              spool=data_dir() / "spool.jsonl", on_spawn=recent.add,
              limits=LimitsStore(data_dir() / "limits.json"), projects=projects,
              sessions=sessions, ran=RanLog(data_dir() / "ran.json"),
              on_front=lambda: front_window(window), on_forget=partial(remove_session_settings, home=data_dir()))

    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    port = asyncio.run_coroutine_threadsafe(hub.serve(), loop).result(timeout=10)

    pid = os.getpid()
    write_instance(instance_file, port, token, pid)
    atexit.register(clear_instance, instance_file, pid)

    params = {"port": port, "token": token, "cwd": folder}
    if explicit:
        params["explicit"] = 1
    query = urlencode(params)
    settings = SettingsStore(data_dir() / "settings.json")
    # the last applied page color, so a light theme doesn't open on a dark window (unreadable: the default)
    background = startup_window_background(settings, AppPrefs(data_dir() / "app.json"))
    api = DesktopApi(recent=recent, projects=projects, layouts=LayoutStore(data_dir() / "layouts.json"),
                     sessions=sessions, settings=settings,
                     updater=Updater(settings, __version__, is_frozen(), make_http_get(__version__), log_dir=data_dir()),
                     recorder=Recorder(ffmpeg))
    set_taskbar_identity()  # before the window: the taskbar then shows Gyrus's icon, not python.exe's
    webview.settings["ALLOW_DOWNLOADS"] = True  # Settings > Theme > Export saves a theme file as a download
    window = webview.create_window(APP_NAME, url=f"{WEB_INDEX}?{query}",
                                   width=1400, height=900, background_color=background, js_api=api)
    api._bind(window)

    def on_closed():
        # Tray mode comes in a later plan; for now closing the window ends every session.
        api.shutdown_capture()
        clear_instance(instance_file, pid)
        asyncio.run_coroutine_threadsafe(hub.close(), loop).result(timeout=10)
        loop.call_soon_threadsafe(loop.stop)

    window.events.loaded += api.watch_drops  # dropped files arrive with their real paths
    window.events.loaded += splash.close  # the page is up: take the splash away (also when it reloads: harmless)
    window.events.closing += api.on_closing  # returns False to hold the window open while the page asks
    window.events.closed += on_closed
    window.events.restored += api.on_restored  # back from minimized: the page redraws its terminals' glyphs
    window.events.maximized += api.on_restored  # minimized -> maximized fires only this one
    webview.start(http_server=True, icon=str(ICON) if ICON.is_file() else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
