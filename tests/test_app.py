import pytest

import gyrus
from gyrus.app import data_dir


def test_data_dir_under_appdata(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert data_dir() == tmp_path / "Gyrus"
    assert data_dir().is_dir()


def test_version_is_0_5_0():
    assert gyrus.__version__ == "1.0.44"


def test_app_creates_mutex():
    """The installer's AppMutex: the app holds a named mutex for as long as it runs."""
    from gyrus.app import APP_MUTEX, claim_app_mutex
    made = []
    handle, existed = claim_app_mutex(creator=lambda name: made.append(name) or (1234, False))
    assert APP_MUTEX == "GyrusAppMutex"
    assert made == ["GyrusAppMutex"]
    assert (handle, existed) == (1234, False)


def test_app_mutex_default_creator_makes_a_named_mutex():
    import ctypes
    from gyrus.app import claim_app_mutex
    name = "GyrusTestMutex-" + str(__import__("os").getpid())
    handle, existed = claim_app_mutex(name=name)
    assert existed is False
    try:
        assert handle
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenMutexW.restype = ctypes.c_void_p
        other = k32.OpenMutexW(0x00100000, False, name)  # SYNCHRONIZE: it exists while we hold it
        assert other
        k32.CloseHandle(ctypes.c_void_p(other))
    finally:
        ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(handle))


def test_main_routes_integration_to_the_cli_without_a_window(monkeypatch):
    import sys
    import gyrus.__main__ as entry
    import gyrus.integration as integration
    seen = []
    monkeypatch.setattr(sys, "argv", ["Gyrus.exe", "--integration", "command", "on"])
    monkeypatch.setattr(integration, "cli", lambda args: seen.append(args) or 0)
    monkeypatch.setattr(entry, "claim_instance", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no mutex")))
    monkeypatch.setattr(entry.webview, "create_window", lambda *a, **k: (_ for _ in ()).throw(AssertionError("window")))
    assert entry.main() == 0
    assert seen == [["command", "on"]]


def test_main_exits_without_starting_when_migration_fails(monkeypatch, tmp_path):
    import sys
    import gyrus.__main__ as entry
    from gyrus import migrate
    old = tmp_path / "Mainframe"
    old.mkdir()
    (old / "settings.json").write_text("{}")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["Gyrus.exe"])
    said = []
    monkeypatch.setattr(migrate, "message_box", said.append)
    monkeypatch.setattr(entry, "migrate_at_startup", lambda o, n: migrate.migrate_at_startup(o, n, notify=said.append))
    monkeypatch.setattr(migrate.shutil, "copy2", lambda *a, **k: (_ for _ in ()).throw(OSError("locked")))
    monkeypatch.setattr(entry, "read_instance", lambda *a: (_ for _ in ()).throw(AssertionError("no hand-off")))
    monkeypatch.setattr(entry, "claim_instance", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no mutex")))
    monkeypatch.setattr(entry.webview, "create_window", lambda *a, **k: (_ for _ in ()).throw(AssertionError("window")))
    assert entry.main() == 0
    assert said == [migrate.COPY_FAILED]
    assert not (tmp_path / "Gyrus" / migrate.MARKER_NAME).exists()


def test_main_always_closes_the_splash(monkeypatch):
    """Whichever way main ends (here: the installer's integration call), the startup splash is told to go."""
    import sys
    import gyrus.__main__ as entry
    import gyrus.integration as integration
    closed = []
    monkeypatch.setattr(entry.splash, "close", lambda: closed.append(1))
    monkeypatch.setattr(sys, "argv", ["Gyrus.exe", "--integration", "command", "on"])
    monkeypatch.setattr(integration, "cli", lambda args: 0)
    assert entry.main() == 0
    assert closed == [1]
    monkeypatch.setattr(integration, "cli", lambda args: (_ for _ in ()).throw(RuntimeError("boom")))
    try:
        entry.main()
    except RuntimeError:
        pass
    assert closed == [1, 1]


def test_importing_main_never_starts_a_splash(monkeypatch):
    """Only running it as a program (python -m gyrus, or entry_app.py) starts the splash, not importing it."""
    import importlib
    import gyrus.__main__ as entry
    from gyrus import splash
    monkeypatch.setattr(splash, "start_early", lambda *a, **k: (_ for _ in ()).throw(AssertionError("started")))
    importlib.reload(entry)


def test_the_migration_message_box_closes_the_splash_first(monkeypatch):
    from gyrus import migrate, splash
    order = []
    monkeypatch.setattr(splash, "close", lambda: order.append("close"))
    import ctypes
    monkeypatch.setattr(ctypes.windll.user32, "MessageBoxW", lambda *a: order.append("box"), raising=False)
    migrate.message_box("hello")
    assert order[0] == "close"


# ---- one instance: the mutex decides, instance.json only says where to hand off ----

class _Stop(Exception):
    """Raised where the app would start for real: the start-up code past the gate isn't run in tests."""


def _gate(monkeypatch, tmp_path, claim, argv=("Gyrus.exe",)):
    import sys
    import gyrus.__main__ as entry
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "argv", list(argv))
    monkeypatch.setattr(entry, "migrate_at_startup", lambda o, n: True)
    monkeypatch.setattr(entry, "claim_instance", lambda *a, **k: claim)
    monkeypatch.setattr(entry, "rotate_spool", lambda d: (_ for _ in ()).throw(_Stop("rotated")))
    monkeypatch.setattr(entry, "prune_session_settings", lambda d: (_ for _ in ()).throw(_Stop("starting")))
    return entry


def test_a_held_mutex_makes_this_launch_hand_off_instead_of_starting(monkeypatch, tmp_path):
    entry = _gate(monkeypatch, tmp_path, (9, True), argv=("Gyrus.exe", str(tmp_path)))
    seen = []

    def wait(read, hand, **k):
        seen.append(hand({"pid": 1, "port": 2, "token": "t"}))
        return True
    monkeypatch.setattr(entry, "hand_off_when_ready", wait)
    monkeypatch.setattr(entry, "hand_off_to", lambda info, folder: seen.append(folder) or True)
    assert entry.main() == 0  # returned: nothing was started (prune_session_settings would have raised)
    assert seen == [str(tmp_path.absolute()), True]


def test_a_held_mutex_and_no_answer_starts_as_the_app_without_touching_the_spool(monkeypatch, tmp_path):
    entry = _gate(monkeypatch, tmp_path, (9, True))
    monkeypatch.setattr(entry, "hand_off_when_ready", lambda *a, **k: False)
    with pytest.raises(_Stop, match="starting"):  # not "rotated": the unresponsive holder may still use the spool
        entry.main()


def test_a_stale_instance_file_is_no_instance_and_costs_no_hand_off(monkeypatch, tmp_path):
    import subprocess
    import sys
    from gyrus.instance import write_instance
    entry = _gate(monkeypatch, tmp_path, (9, False))
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    write_instance(tmp_path / "Gyrus" / "instance.json", 1, "tok", dead.pid)
    monkeypatch.setattr(entry, "hand_off_to", lambda *a: (_ for _ in ()).throw(AssertionError("sent the token to a stale port")))
    with pytest.raises(_Stop, match="rotated"):  # sole instance: the spool is rotated, the app starts
        entry.main()


def test_a_live_instance_without_the_mutex_still_gets_the_hand_off(monkeypatch, tmp_path):
    import os
    from gyrus.instance import write_instance
    entry = _gate(monkeypatch, tmp_path, (0, False))
    write_instance(tmp_path / "Gyrus" / "instance.json", 1, "tok", os.getpid())  # alive, and python
    monkeypatch.setattr(entry, "hand_off_to", lambda info, folder: True)
    assert entry.main() == 0




def test_set_taskbar_identity_uses_own_app_id():
    from gyrus import app
    seen = []
    assert app.set_taskbar_identity(lambda s: seen.append(s) or 0) is True
    assert seen == ["Gyrus.Gyrus"]
    assert app.set_taskbar_identity(lambda s: 1) is False


def test_setup_logging_writes_to_the_data_dir(tmp_path):
    import logging
    from gyrus import app
    root = logging.getLogger("gyrus")
    before = list(root.handlers)
    try:
        path = app.setup_logging(tmp_path)
        logging.getLogger("gyrus.x").info("hello log")
        for h in root.handlers:
            h.flush()
        assert path == tmp_path / "gyrus.log" and "hello log" in path.read_text(encoding="utf-8")
    finally:
        for h in list(root.handlers):
            if h not in before:
                root.removeHandler(h)
                h.close()
