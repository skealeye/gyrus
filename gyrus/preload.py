"""Warm the slow imports on a background thread while the main thread does its own startup work.

pywebview loads its WinForms backend (pythonnet: the CLR, System.Windows.Forms) the first time webview.start() runs,
about 0.9 s on the main thread after everything else is done. Importing it earlier on a daemon thread overlaps that
with the other imports and the hub start. Only the import moves: the window, the message loop and
Application.EnableVisualStyles (webview.start -> guilib.initialize -> setup_app) stay on the main thread, and the
import lock makes the main thread wait for a half-done import rather than race it. Stdlib-only and never raises:
if the thread fails, webview.start() simply imports the backend itself, as it always did.
"""

import os
import sys
import threading

_thread: threading.Thread | None = None


def _run() -> None:
    try:
        import webview.platforms.winforms  # noqa: F401  (pywebview's Windows backend; also imports webview itself)
    except BaseException:  # the main thread's own import will raise the real error where it is handled
        pass


def start(argv=None, *, environ=None, target=None) -> bool:
    """Start the preload thread unless it can't help (not Windows, installer call, splash child, a GUI forced by
    PYWEBVIEW_GUI, which pywebview's backend reads at import time) or another Gyrus runs (this launch only hands off).
    Returns whether a thread was started."""
    global _thread
    argv = sys.argv if argv is None else argv
    environ = os.environ if environ is None else environ
    try:
        if sys.platform != "win32" or argv[1:2] in (["--integration"], ["--splash"]) or "PYWEBVIEW_GUI" in environ:
            return False
        if _thread is not None:
            return False
        from gyrus.splash import another_instance_running
        if another_instance_running():
            return False
        _thread = threading.Thread(target=target or _run, name="gyrus-preload", daemon=True)
        _thread.start()
        return True
    except Exception:
        return False
