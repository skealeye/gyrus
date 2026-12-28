import re
import sys
import time

import pytest

from gyrus.pty.session import PtySession


def read_until_exit(s: PtySession, limit: float = 10.0) -> bytes:
    out = b""
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        out += s.read(0.05)
        if not s.is_alive():
            out += s.read(0.2)
            break
    return out


def read_until(s: PtySession, needle: bytes, limit: float = 10.0) -> bytes:
    out = b""
    deadline = time.monotonic() + limit
    while needle not in out and time.monotonic() < deadline:
        out += s.read(0.05)
    return out


def test_echo_roundtrip(tmp_path):
    s = PtySession(["cmd", "/c", "echo hello-mf"], cwd=str(tmp_path))
    s.start()
    assert b"hello-mf" in read_until_exit(s)


def test_write_reaches_child(tmp_path):
    s = PtySession([sys.executable, "-c", "print(input()[::-1])"], cwd=str(tmp_path))
    s.start()
    time.sleep(0.5)
    s.write("abc\r\n")
    assert b"cba" in read_until(s, b"cba")
    s.kill()


def test_resize_does_not_raise(tmp_path):
    s = PtySession(["cmd"], cwd=str(tmp_path))
    s.start()
    s.resize(100, 40)
    assert s.is_alive()
    s.kill()


def test_spawn_missing_executable_reports_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="no-such-exe-mf"):
        PtySession(["no-such-exe-mf"], cwd=str(tmp_path)).start()


def test_finished_only_after_all_output_drained(tmp_path):
    flood = tmp_path / "flood.py"
    flood.write_text(r'print("\n".join(f"L{i}" for i in range(20000)))')
    s = PtySession([sys.executable, str(flood)], cwd=str(tmp_path))
    s.start()
    out = b""
    deadline = time.monotonic() + 30
    while not s.finished() and time.monotonic() < deadline:
        out += s.read(0.05)
    out += s.read(0)
    assert s.finished()
    nums = [int(n) for n in re.findall(r"L(\d+)", out.decode())]
    assert nums[-1] == 19999
    assert len(set(nums)) == 20000


def test_finished_does_not_wait_for_winpty_eof(tmp_path):
    s = PtySession(["cmd", "/c", "echo quick-mf"], cwd=str(tmp_path))
    s.start()
    out = b""
    t0 = time.monotonic()
    while not s.finished() and time.monotonic() - t0 < 10:
        out += s.read(0.02)
    elapsed = time.monotonic() - t0
    out += s.read(0)
    assert b"quick-mf" in out
    assert elapsed < 2.5  # winpty's EOF alone takes ~5 s


def test_trailing_output_right_before_exit_is_all_delivered(tmp_path):
    child = tmp_path / "tail.py"
    child.write_text(
        "import sys, time\n"
        "print('HEAD', flush=True)\n"
        "time.sleep(0.4)\n"
        "for i in range(300): print(f'T{i}')\n"
        "sys.stdout.flush()\n"
        "sys.stdout.write('LAST')\n"
    )
    s = PtySession([sys.executable, str(child)], cwd=str(tmp_path))
    s.start()
    out = b""
    t0 = time.monotonic()
    while not s.finished() and time.monotonic() - t0 < 15:
        out += s.read(0.02)
    out += s.read(0)
    text = out.decode()
    assert "HEAD" in text and "T299" in text and "LAST" in text
    assert len(set(re.findall(r"T(\d+)", text))) == 300


class _DeadProc:
    def isalive(self):
        return False

    exitstatus = 0


def _fake_session() -> PtySession:
    import threading
    s = PtySession(["x"], cwd=".")
    s._proc = _DeadProc()
    stop = threading.Event()
    s._reader = threading.Thread(target=stop.wait, daemon=True)  # alive: winpty EOF has not come
    s._reader.start()
    s._stop = stop
    return s


def test_finished_waits_for_the_quiet_period_and_queued_output():
    from gyrus.pty import session as mod
    s = _fake_session()
    try:
        assert not s.finished()  # first look: just exited
        s._out.put(b"queued")
        s._last_data_at = time.monotonic()
        time.sleep(mod.QUIET_AFTER_EXIT + 0.1)
        assert not s.finished()  # still queued: never finished with output unread
        assert s.read(0) == b"queued"
        assert not s.finished() or time.monotonic() - s._last_data_at > mod.QUIET_AFTER_EXIT
        time.sleep(mod.QUIET_AFTER_EXIT + 0.1)
        assert s.finished()
    finally:
        s._stop.set()


def test_late_output_restarts_the_quiet_period():
    from gyrus.pty import session as mod
    s = _fake_session()
    try:
        s.finished()
        time.sleep(mod.QUIET_AFTER_EXIT * 0.7)
        s._last_data_at = time.monotonic()  # a byte arrives just before the window closes
        s._out.put(b"x")
        s.read(0)
        time.sleep(mod.QUIET_AFTER_EXIT * 0.5)
        assert not s.finished()
        time.sleep(mod.QUIET_AFTER_EXIT * 0.7)
        assert s.finished()
    finally:
        s._stop.set()


# ---- v1.0.8: bounded output buffer (backpressure on the reader thread) ----

FLOOD_CODE = ("import sys\nfor b in range(0, {n}, 1000):\n"
              "    sys.stdout.write(''.join('L%07d ' % i + 'x' * 40 + chr(10) for i in range(b, b + 1000)))\n")


class _EndlessProc:
    """A child that always has more to say (4 KB per read), until stopped."""
    exitstatus = 0

    def __init__(self):
        self.reads = 0
        self.stopped = False

    def read(self, n):
        if self.stopped:
            raise EOFError
        self.reads += 1
        return "y" * 4096

    def isalive(self):
        return not self.stopped

    def terminate(self, force=False):
        self.stopped = True


def _endless_session(monkeypatch, cap):
    import threading
    from gyrus.pty import session as mod
    monkeypatch.setattr(mod, "MAX_QUEUED_BYTES", cap)
    s = PtySession(["x"], cwd=".")
    s._proc = _EndlessProc()
    s._reader = threading.Thread(target=s._pump, daemon=True)
    s._reader.start()
    return s


def test_unread_output_stops_at_the_cap_and_resumes_when_read(monkeypatch):
    s = _endless_session(monkeypatch, 64 * 1024)
    try:
        time.sleep(0.5)  # nobody reads: the reader thread must wait instead of queueing without end
        reads = s._proc.reads
        assert s._queued <= 64 * 1024 + 4096
        assert reads <= 64 * 1024 // 4096 + 1
        time.sleep(0.3)
        assert s._proc.reads == reads  # still waiting
        got = s.read(0.05)
        assert len(got) >= 64 * 1024
        time.sleep(0.5)
        assert s._proc.reads > reads  # room again: the reader went on
        assert s._queued <= 64 * 1024 + 4096
    finally:
        s.kill()


def test_kill_releases_a_reader_waiting_on_a_full_buffer(monkeypatch):
    s = _endless_session(monkeypatch, 16 * 1024)
    time.sleep(0.3)
    assert s._reader.is_alive() and s._queued >= 16 * 1024
    s.kill()
    s._reader.join(5)
    assert not s._reader.is_alive()  # it saw EOF instead of waiting for a consumer that never comes


def test_a_real_child_flooding_an_unread_session_is_bounded_and_completes(tmp_path, monkeypatch):
    from gyrus.pty import session as mod
    monkeypatch.setattr(mod, "MAX_QUEUED_BYTES", 64 * 1024)
    s = PtySession([sys.executable, "-c", FLOOD_CODE.format(n=100000)], cwd=str(tmp_path))
    s.start()
    try:
        time.sleep(2.0)
        assert s._queued <= 64 * 1024 + 4096 * 4
        got = b""
        deadline = time.monotonic() + 30
        while not s.finished() and time.monotonic() < deadline:
            got += s.read(0.05)
        assert s.finished()
        assert b"L0099999" in got  # (ConPTY itself may coalesce what scrolled by while nobody read)
    finally:
        s.kill()


def test_a_five_megabyte_burst_arrives_intact_with_a_consumer(tmp_path):
    import re
    s = PtySession([sys.executable, "-c", FLOOD_CODE.format(n=100000)], cwd=str(tmp_path))
    s.start()
    got = b""
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        got += s.read(0.05)
        if b"L0099999" in got:
            break
    nums = [int(n) for n in re.findall(rb"L(\d{7}) x", got)]
    assert len(got) > 4_500_000
    assert nums == list(range(100000))
    s.kill()
