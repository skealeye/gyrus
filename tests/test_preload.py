"""gyrus/preload.py: the background warm-up of pywebview's WinForms backend. The import itself is only checked by
hand (it loads the CLR); here when the thread starts and that a failing preload is harmless."""

import subprocess
import sys

import pytest

from gyrus import preload

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="WinForms backend")


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(preload, "_thread", None)
    monkeypatch.setattr("gyrus.splash.another_instance_running", lambda: False)


def test_starts_a_daemon_thread_running_the_target():
    ran = []
    assert preload.start(["gyrus"], environ={}, target=lambda: ran.append(1)) is True
    preload._thread.join(5)
    assert ran == [1] and preload._thread.daemon


@pytest.mark.parametrize("argv", [["gyrus", "--integration", "x"], ["gyrus", "--splash"]])
def test_not_for_the_installer_call_or_the_splash_child(argv):
    assert preload.start(argv, environ={}, target=lambda: None) is False
    assert preload._thread is None


def test_not_when_a_gui_is_forced():
    assert preload.start(["gyrus"], environ={"PYWEBVIEW_GUI": "cef"}, target=lambda: None) is False


def test_not_when_another_gyrus_runs(monkeypatch):
    monkeypatch.setattr("gyrus.splash.another_instance_running", lambda: True)
    assert preload.start(["gyrus"], environ={}, target=lambda: None) is False


def test_only_once():
    assert preload.start(["gyrus"], environ={}, target=lambda: None) is True
    assert preload.start(["gyrus"], environ={}, target=lambda: None) is False


def test_a_failing_import_is_swallowed(monkeypatch):
    monkeypatch.setitem(sys.modules, "webview.platforms.winforms", None)  # makes the import raise ImportError
    preload._run()  # must not raise


def test_start_never_raises(monkeypatch):
    monkeypatch.setattr("gyrus.splash.another_instance_running", lambda: 1 / 0)
    assert preload.start(["gyrus"], environ={}) is False


def test_importing_the_module_loads_no_webview_or_clr():
    code = "import sys, gyrus.preload; print(any(m in sys.modules for m in ('webview', 'clr')))"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60).stdout
    assert out.strip() == "False"
