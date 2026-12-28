"""gyrus/splash.py: the startup splash. The window itself is only looked at by hand; here the pure helpers, the
app side (when to start, how to signal) and the child's closing rules (event, app death, timeout) are tested, the
child with --no-window so nothing flashes on screen."""

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from gyrus import splash

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Win32 splash")
SCRIPT = Path(splash.__file__)


# ---- pure helpers ----

def test_palette_follows_the_background_lightness():
    dark = splash.palette("#0c0d10")
    assert (dark["title"], dark["sub"]) == splash.TEXT_DARK and dark["bg"] == "#0c0d10"
    light = splash.palette("#f6f8fa")
    assert (light["title"], light["sub"]) == splash.TEXT_LIGHT
    assert splash.valid_color(dark["border"]) and dark["border"] != dark["bg"]


def test_read_background(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text('{"windowBackground": "#1a1b1e"}')
    assert splash.read_background(f) == "#1a1b1e"
    for bad in ('{"windowBackground": "red"}', '{"windowBackground": 5}', "[1]", "not json", ""):
        f.write_text(bad)
        assert splash.read_background(f) == splash.DEFAULT_BACKGROUND
    assert splash.read_background(tmp_path / "missing.json") == splash.DEFAULT_BACKGROUND


def test_default_background_matches_the_apps():
    from gyrus.settings import DEFAULT_WINDOW_BACKGROUND
    assert splash.DEFAULT_BACKGROUND == DEFAULT_WINDOW_BACKGROUND
    from gyrus.app import APP_MUTEX
    assert splash.APP_MUTEX == APP_MUTEX


@pytest.mark.parametrize("scale,height", [(1.0, 360), (1.25, 540), (1.5, 540), (1.75, 720), (2.0, 720), (2.5, 1080),
                                          (3.0, 1080), (4.0, 1080), (0.75, 360)])
def test_pick_height(scale, height):
    assert splash.pick_height(scale) == height


def test_layout_scales_and_centres_the_art():
    one = splash.layout(1.0, 363, 360, 360)
    assert one["w"] == 440 and one["art_x"] == (440 - 363) // 2
    assert one["title_y"] > one["art_y"] + one["art_h"] and one["sub_y"] > one["title_y"]
    assert one["h"] >= one["sub_y"] + one["sub_h"]
    two = splash.layout(2.0, 726, 720, 720)
    assert two["w"] == 880 and two["h"] == 2 * one["h"]


def test_parse_args():
    got = splash.parse_args(["--event", "e", "--parent", "7", "--no-window", "junk", "--timeout"])
    assert got == {"event": "e", "parent": "7", "no_window": True}


def test_build_command_source_and_frozen():
    kw = dict(executable="py.exe", script="splash.py", event="E", parent=9, version="1.2.3", art_dir="A", settings="S")
    src = splash.build_command(frozen=False, **kw)
    assert src[:4] == ["py.exe", "-I", "-S", "splash.py"] and "--parent" in src and src[src.index("--parent") + 1] == "9"
    frozen = splash.build_command(frozen=True, **kw)
    assert frozen[:2] == ["py.exe", "--splash"] and "-I" not in frozen
    assert splash.parse_args(frozen[2:])["event"] == "E"


# ---- the wait loop ----

def clock(times):
    it = iter(times)
    return lambda: next(it)


def test_wait_loop_pumps_messages_until_the_event():
    answers = iter(["message", "message", "timeout", "event"])
    pumped = []
    why = splash.wait_loop(lambda ms: next(answers), lambda: pumped.append(1), lambda: 0.0, 10.0)
    assert why == "event" and len(pumped) == 2


def test_wait_loop_ends_when_the_app_dies():
    assert splash.wait_loop(lambda ms: "parent", lambda: None, lambda: 0.0, 10.0) == "parent"


def test_wait_loop_times_out_at_the_deadline():
    waits = []
    why = splash.wait_loop(lambda ms: waits.append(ms) or "timeout", lambda: None, clock([0, 4, 9, 10.5]), 10.0)
    assert why == "timeout" and waits == [10000, 6000, 1000]  # never waits past the deadline


# ---- the app side ----

@pytest.fixture
def fresh(monkeypatch):
    monkeypatch.setattr(splash, "_event", 0)
    monkeypatch.delenv(splash.DISABLE_ENV, raising=False)


def test_start_spawns_the_child_with_the_event_and_close_signals_it(fresh):
    spawned = []
    assert splash.start_early(["Gyrus"], running=lambda: False, spawn=spawned.append) is True
    (cmd,) = spawned
    args = splash.parse_args(cmd[cmd.index(str(SCRIPT)) + 1:])
    assert args["parent"] == str(os.getpid()) and args["version"]
    assert (Path(args["art"]) / "splash-360.bin").is_file()
    k = splash._kernel32()
    k.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    # what the child does: open the app's event by name; it is not signaled until close()
    opened = k.CreateEventW(None, True, False, args["event"])
    assert k.WaitForSingleObject(opened, 0) == 258
    splash.close()
    splash.close()  # twice is fine
    assert k.WaitForSingleObject(opened, 0) == 0
    k.CloseHandle(opened)


def test_close_without_a_splash_is_a_no_op(fresh):
    splash.close()


@pytest.mark.parametrize("argv", [["Gyrus", "--integration", "x"], ["Gyrus", "--splash"]])
def test_no_splash_for_the_installers_call_or_the_child_itself(fresh, argv):
    assert splash.start_early(argv, running=lambda: False, spawn=lambda c: pytest.fail("spawned")) is False


def test_no_splash_when_another_instance_runs(fresh):
    """A launch that only hands off to the running Gyrus must not flash a splash."""
    assert splash.start_early(["Gyrus"], running=lambda: True, spawn=lambda c: pytest.fail("spawned")) is False


def test_no_splash_when_disabled_by_env(fresh, monkeypatch):
    monkeypatch.setenv(splash.DISABLE_ENV, "1")
    assert splash.start_early(["Gyrus"], running=lambda: False, spawn=lambda c: pytest.fail("spawned")) is False


def test_spawn_failure_never_raises_and_leaves_no_splash(fresh):
    def boom(cmd):
        raise OSError("no")
    assert splash.start_early(["Gyrus"], running=lambda: False, spawn=boom) is False
    assert splash._event == 0
    splash.close()


def test_a_failing_instance_check_never_raises(fresh):
    def boom():
        raise OSError("no")
    assert splash.start_early(["Gyrus"], running=boom, spawn=lambda c: pytest.fail("spawned")) is False


def test_the_mutex_check_sees_a_held_mutex():
    from gyrus.app import _create_named_mutex
    name = "GyrusSplashTestMutex"
    saved = splash.APP_MUTEX
    try:
        splash.APP_MUTEX = name
        assert splash.another_instance_running() is False
        handle = _create_named_mutex(name)
        assert splash.another_instance_running() is True
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(handle))
        assert splash.another_instance_running() is False
    finally:
        splash.APP_MUTEX = saved


# ---- the child process (no window) ----

def child(event, parent, timeout=20, *extra):
    return subprocess.Popen([sys.executable, "-I", "-S", str(SCRIPT), "--event", event, "--parent", str(parent),
                             "--timeout", str(timeout), "--no-window", *extra])


def make_event(name):
    k = splash._kernel32()
    return k, k.CreateEventW(None, True, False, name)


def test_child_exits_when_the_event_is_set():
    k, ev = make_event("Local\\GyrusSplashTest-event")
    p = child("Local\\GyrusSplashTest-event", os.getpid())
    try:
        time.sleep(0.5)
        assert p.poll() is None  # waits while nothing happens
        k.SetEvent(ev)
        assert p.wait(timeout=5) == 0
    finally:
        p.kill()
        k.CloseHandle(ev)


def test_child_exits_after_the_timeout():
    t0 = time.monotonic()
    p = child("Local\\GyrusSplashTest-timeout", os.getpid(), timeout=1)
    assert p.wait(timeout=10) == 0
    assert 0.8 < time.monotonic() - t0 < 6


def test_child_exits_when_the_app_dies():
    app = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    p = child("Local\\GyrusSplashTest-parent", app.pid)
    try:
        time.sleep(0.5)
        assert p.poll() is None
        app.kill()
        t0 = time.monotonic()
        assert p.wait(timeout=5) == 0
        assert time.monotonic() - t0 < 3
    finally:
        app.kill()
        p.kill()


def test_child_exits_at_once_when_the_app_is_already_gone():
    app = subprocess.Popen([sys.executable, "-c", "pass"])
    app.wait()
    t0 = time.monotonic()
    assert child("Local\\GyrusSplashTest-gone", app.pid).wait(timeout=10) == 0
    assert time.monotonic() - t0 < 5


def test_child_with_bad_arguments_exits_quietly():
    p = subprocess.run([sys.executable, "-I", "-S", str(SCRIPT), "--parent", "abc"], timeout=10)
    assert p.returncode == 0
