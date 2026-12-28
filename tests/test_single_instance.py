"""One Gyrus at a time: the named mutex is the gate (not instance.json), a second launch waits for the first to
finish starting and hands off, and a stale instance.json (crash) is not an instance."""

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from gyrus import app, instance
from gyrus.instance import hand_off_when_ready, live_instance, pid_is_gyrus, write_instance

ROOT = Path(__file__).resolve().parent.parent


def _close(handle):
    ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(handle))


# ---- the mutex ----

def test_claim_reports_whether_the_mutex_existed():
    name = f"GyrusTestClaim-{os.getpid()}"
    h1, existed1 = app.claim_app_mutex(name=name)
    try:
        assert h1 and existed1 is False
        h2, existed2 = app.claim_app_mutex(name=name)
        assert h2 and existed2 is True  # ERROR_ALREADY_EXISTS from CreateMutexW
        _close(h2)
    finally:
        _close(h1)
    h3, existed3 = app.claim_app_mutex(name=name)  # every handle closed: the name is free again
    assert existed3 is False
    _close(h3)


def test_claim_with_a_custom_creator_and_a_failing_one():
    assert app.claim_app_mutex(name="x", creator=lambda n: (7, True)) == (7, True)
    assert app.claim_app_mutex(name="x", creator=lambda n: (_ for _ in ()).throw(OSError("no"))) == (0, False)


def test_the_process_claim_is_made_once_and_remembered(monkeypatch):
    monkeypatch.setattr(app, "_claim", None)
    made = []
    creator = lambda n: made.append(n) or (5, True)  # noqa: E731
    assert app.claimed() is None
    assert app.claim_instance(creator=creator) == (5, True)
    assert app.claim_instance(creator=creator) == (5, True)
    assert made == [app.APP_MUTEX]
    assert app.claimed() == (5, True)


def test_the_startup_checks_follow_the_claim(monkeypatch):
    """Once this process has claimed the mutex, the splash and preload must not mistake its own mutex for another
    Gyrus: they read the claim, not the mutex."""
    from gyrus import splash
    monkeypatch.setattr(app, "_claim", (5, False))
    assert splash.another_instance_running() is False
    monkeypatch.setattr(app, "_claim", (5, True))
    assert splash.another_instance_running() is True


RACER = """
import sys, time
sys.path.insert(0, {root!r})
from gyrus.app import claim_app_mutex
name, start, hold = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
while time.time() < start:
    pass
handle, existed = claim_app_mutex(name=name)
print("EXISTED" if existed else "FIRST", flush=True)
time.sleep(hold)
"""


def test_near_simultaneous_launches_only_one_is_first(tmp_path):
    script = tmp_path / "racer.py"
    script.write_text(RACER.format(root=str(ROOT)), encoding="utf-8")
    name = f"GyrusRace-{os.getpid()}-{int(time.time())}"
    for attempt in range(3):
        start = time.time() + 2.0
        procs = [subprocess.Popen([sys.executable, str(script), f"{name}{attempt}", str(start), "1.0"],
                                  stdout=subprocess.PIPE, text=True) for _ in range(6)]
        outs = [p.communicate(timeout=30)[0].strip() for p in procs]
        assert sorted(outs) == ["EXISTED"] * 5 + ["FIRST"], outs


def test_the_name_is_free_once_the_holder_exits(tmp_path):
    script = tmp_path / "racer.py"
    script.write_text(RACER.format(root=str(ROOT)), encoding="utf-8")
    name = f"GyrusExit-{os.getpid()}"
    p = subprocess.run([sys.executable, str(script), name, "0", "0"], capture_output=True, text=True, timeout=30)
    assert p.stdout.strip() == "FIRST"
    h, existed = app.claim_app_mutex(name=name)
    assert existed is False
    _close(h)


# ---- is the recorded process a live Gyrus? ----

def test_pid_is_gyrus_accepts_python_and_rejects_others():
    assert pid_is_gyrus(os.getpid()) is True  # the test runs under python.exe
    assert pid_is_gyrus(None) is False and pid_is_gyrus("x") is False and pid_is_gyrus(0) is False
    assert pid_is_gyrus(4_000_000_000) is False
    sleeper = subprocess.Popen(["cmd", "/c", "ping -n 20 127.0.0.1 >nul"], creationflags=0x08000000)
    try:
        assert pid_is_gyrus(sleeper.pid) is False  # alive, but cmd.exe: a reused pid
    finally:
        sleeper.kill()
        sleeper.wait()
    assert pid_is_gyrus(sleeper.pid) is False  # dead


def test_live_instance_treats_a_stale_file_as_no_instance(tmp_path):
    f = tmp_path / "instance.json"
    assert live_instance(f) is None
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    write_instance(f, 1234, "tok", dead.pid)
    assert live_instance(f) is None  # a crash left it behind
    write_instance(f, 1234, "tok", os.getpid())
    assert live_instance(f) == {"port": 1234, "token": "tok", "pid": os.getpid()}
    f.write_text('{"port": 1, "token": "t"}', encoding="utf-8")  # no pid: can't be verified
    assert live_instance(f) is None


# ---- a second launch waits for the first to finish starting ----

class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def _wait(reads, hand, clock, timeout=15.0, alive=lambda info: True):
    it = iter(reads)
    last = [None]

    def read():
        last[0] = next(it, last[0])
        return last[0]

    return hand_off_when_ready(read, hand, timeout=timeout, interval=0.5, alive=alive,
                               now=clock.now, sleep=clock.sleep)


def test_waits_for_instance_json_then_hands_off():
    c, info, seen = Clock(), {"port": 1, "token": "t", "pid": 9}, []
    assert _wait([None, None, None, info], lambda i: seen.append(i) or True, c) is True
    assert seen == [info] and c.t == 1.5  # three polls waited, handed off on the fourth read


def test_hands_off_at_once_when_the_instance_is_already_up():
    c, info = Clock(), {"port": 1, "token": "t", "pid": 9}
    assert _wait([info], lambda i: True, c) is True and c.t == 0


def test_a_failed_hand_off_is_retried_while_the_first_still_starts():
    c, info, results = Clock(), {"port": 1, "token": "t", "pid": 9}, iter([False, False, True])
    assert _wait([info], lambda i: next(results), c) is True


def test_gives_up_after_the_timeout_when_no_instance_ever_appears():
    c = Clock()
    assert _wait([None], lambda i: True, c, timeout=15.0) is False
    assert 15.0 <= c.t < 16.0  # bounded


def test_a_stale_file_is_waited_past_not_handed_off_to():
    c, info = Clock(), {"port": 1, "token": "t", "pid": 9}
    assert _wait([info], lambda i: pytest.fail("handed a token to a dead process"), c, timeout=3.0,
                 alive=lambda i: False) is False


def test_the_real_hand_off_never_raises(tmp_path):
    f = tmp_path / "instance.json"
    t0 = time.monotonic()
    assert instance.hand_off_when_ready(lambda: instance.live_instance(f), lambda i: True, timeout=0.3,
                                        interval=0.05) is False
    assert time.monotonic() - t0 < 2
