import subprocess
import sys

import pytest

from gyrus.pty import console
from gyrus.pty.console import ALLOC_CONSOLE_MODE_NO_WINDOW, ATTACH_TRIES, CREATE_NO_WINDOW, ensure_windowless_console


class FakeKernel32:
    def __init__(self, has_console=False, with_options=True, hresult=0, attach_ok=True, attach_after=0):
        self.attach_after = attach_after  # failed AttachConsole calls before one works (helper console not up)
        self.has_console = has_console
        self.hresult = hresult
        self.attach_ok = attach_ok
        self.calls = []
        if with_options:
            self.AllocConsoleWithOptions = FakeAlloc(self._alloc)

    def GetConsoleProcessList(self, procs, n):
        return 1 if self.has_console else 0

    def _alloc(self, options, result):
        self.calls.append(("alloc", options._obj.mode, options._obj.useShowWindow))
        return self.hresult


class FakeAlloc:
    """ctypes function objects carry restype; a bound method can't take attributes, so wrap it."""

    def __init__(self, fn):
        self.fn = fn
        self.restype = None

    def __call__(self, *a):
        return self.fn(*a)


def kernel(**kw):
    k = FakeKernel32(**kw)
    def attach(pid):
        k.calls.append(("attach", pid))
        return k.attach_ok and len([c for c in k.calls if c[0] == "attach"]) > k.attach_after
    k.AttachConsole = attach
    return k


class FakeHelper:
    pid = 4242

    def __init__(self, log):
        self.log = log

    def kill(self):
        self.log.append("kill")


def popen_recorder(log, fail=False):
    def popen(argv, **kw):
        log.append(("popen", argv, kw["creationflags"]))
        if fail:
            raise OSError("no cmd")
        return FakeHelper(log)
    return popen


def no_popen(*a, **kw):
    raise AssertionError("helper must not start")


def test_existing_console_is_left_alone():
    k = kernel(has_console=True)
    assert ensure_windowless_console(k, no_popen) == "existing"
    assert k.calls == []


def test_allocates_a_console_with_no_window():
    k = kernel()
    assert ensure_windowless_console(k, no_popen) == "no-window"
    assert k.calls == [("alloc", ALLOC_CONSOLE_MODE_NO_WINDOW, 0)]


def test_older_windows_attaches_to_a_windowless_helper_console_then_ends_it():
    k, log = kernel(with_options=False), []
    assert ensure_windowless_console(k, popen_recorder(log)) == "attached"
    assert log[0][2] == CREATE_NO_WINDOW
    assert ("attach", FakeHelper.pid) in k.calls and log[-1] == "kill"


def test_attach_retries_until_the_helper_console_is_up():
    k, log, naps = kernel(with_options=False, attach_after=2), [], []
    assert ensure_windowless_console(k, popen_recorder(log), naps.append) == "attached"
    assert [c for c in k.calls if c[0] == "attach"] == [("attach", FakeHelper.pid)] * 3 and len(naps) == 2


def test_failed_alloc_falls_back_to_the_helper():
    k, log = kernel(hresult=-2147024891), []  # E_ACCESSDENIED
    assert ensure_windowless_console(k, popen_recorder(log)) == "attached"


def test_nothing_works_reports_failed_without_raising():
    k, log, naps = kernel(with_options=False, attach_ok=False), [], []
    assert ensure_windowless_console(k, popen_recorder(log), naps.append) == "failed"
    assert log[-1] == "kill" and len(naps) == ATTACH_TRIES
    assert ensure_windowless_console(kernel(with_options=False), popen_recorder([], fail=True)) == "failed"


def test_unexpected_error_reports_failed():
    class Broken:
        def GetConsoleProcessList(self, *a):
            raise OSError("boom")
    assert ensure_windowless_console(Broken(), no_popen) == "failed"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows console")
def test_real_call_under_pytest_sees_the_existing_console():
    # pytest runs in a console, so the real path must not touch it
    if not console._has_console(__import__("ctypes").WinDLL("kernel32")):
        pytest.skip("no console")
    assert ensure_windowless_console() == "existing"


def test_session_start_ensures_the_console_before_spawning(monkeypatch, tmp_path):
    from gyrus.pty import session

    order = []
    monkeypatch.setattr(session, "ensure_windowless_console", lambda: order.append("console"))

    class Spawned:
        def read(self, n):
            raise EOFError

    monkeypatch.setattr(session.PtyProcess, "spawn", staticmethod(lambda *a, **kw: order.append("spawn") or Spawned()))
    s = session.PtySession([sys.executable, "-c", "pass"], cwd=str(tmp_path))
    s.start()
    assert order == ["console", "spawn"]
