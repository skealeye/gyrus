"""A session's whole process tree dies with it: on kill(), and when Gyrus itself ends (even by a crash). Claude's
own children (MCP servers, dev servers, bash tools) are often detached from the console, so closing the
pseudo-console doesn't reach them."""

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from gyrus.pty import jobs
from gyrus.pty.session import PtySession

ROOT = Path(__file__).resolve().parent.parent.parent
DETACHED = 0x00000008
NO_WINDOW = 0x08000000

PARENT = """
import subprocess, sys, time
out, flags = sys.argv[1], int(sys.argv[2])
g = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], creationflags=flags)
open(out, "w").write(str(g.pid))
time.sleep(120)
"""


def alive(pid: int) -> bool:
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    code = ctypes.c_ulong()
    k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
    k.CloseHandle(ctypes.c_void_p(h))
    return code.value == 259


def wait_for(pred, limit=10.0):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.05)
    return pred()


def kill_pid(pid):
    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)


@pytest.fixture
def parent_script(tmp_path):
    p = tmp_path / "parent.py"
    p.write_text(PARENT, encoding="utf-8")
    return p


def start_tree(tmp_path, parent_script, flags, name="gpid.txt"):
    out = tmp_path / name
    s = PtySession([sys.executable, str(parent_script), str(out), str(flags)], cwd=str(tmp_path))
    s.start()
    assert wait_for(lambda: out.exists() and out.read_text().isdigit())
    return s, int(out.read_text())


@pytest.mark.parametrize("flags", [0, DETACHED, NO_WINDOW], ids=["inherits-console", "detached", "no-window"])
def test_kill_ends_the_whole_tree(tmp_path, parent_script, flags):
    s, grandchild = start_tree(tmp_path, parent_script, flags)
    try:
        assert alive(grandchild)
        s.kill()
        assert wait_for(lambda: not alive(grandchild), 5.0), "the session's grandchild outlived kill()"
        assert not s.is_alive()
    finally:
        kill_pid(grandchild)


def test_kill_leaves_other_sessions_and_outside_processes_alone(tmp_path, parent_script):
    outside = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    s1, g1 = start_tree(tmp_path, parent_script, DETACHED, "g1.txt")
    s2, g2 = start_tree(tmp_path, parent_script, DETACHED, "g2.txt")
    try:
        s1.kill()
        assert wait_for(lambda: not alive(g1), 5.0)
        time.sleep(0.5)
        assert alive(g2) and outside.poll() is None
    finally:
        s2.kill()
        outside.kill()
        kill_pid(g1)
        kill_pid(g2)
    assert wait_for(lambda: not alive(g2), 5.0)


def test_kill_twice_and_after_exit_is_fine(tmp_path):
    s = PtySession(["cmd", "/c", "echo hi"], cwd=str(tmp_path))
    s.start()
    assert wait_for(lambda: not s.is_alive())
    s.kill()
    s.kill()


def test_a_session_that_never_started_can_be_killed(tmp_path):
    PtySession([sys.executable], cwd=str(tmp_path)).kill()


CRASHER = """
import subprocess, sys, time
sys.path.insert(0, {root!r})
from gyrus.pty.session import PtySession
out = sys.argv[1]
s = PtySession([sys.executable, {parent!r}, out, "8"], cwd={root!r})
s.start()
while not (open(out).read() if __import__("os").path.exists(out) else ""):
    time.sleep(0.05)
print("READY", flush=True)
time.sleep(120)
"""


def test_the_tree_dies_when_gyrus_is_killed_hard(tmp_path, parent_script):
    """A crash (or the task manager's End task) never runs kill(): closing the job's handle with the process does."""
    out = tmp_path / "crash.txt"
    script = tmp_path / "crasher.py"
    script.write_text(CRASHER.format(root=str(ROOT), parent=str(parent_script)), encoding="utf-8")
    app = subprocess.Popen([sys.executable, str(script), str(out)], stdout=subprocess.PIPE, text=True)
    grandchild = None
    try:
        assert app.stdout.readline().strip() == "READY"
        grandchild = int(out.read_text())
        assert alive(grandchild)
        app.kill()  # TerminateProcess: no atexit, no finally
        app.wait(10)
        assert wait_for(lambda: not alive(grandchild), 5.0), "a crashed Gyrus left its session's tree running"
    finally:
        app.kill()
        if grandchild:
            kill_pid(grandchild)


def test_a_job_that_cannot_be_made_is_not_fatal(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "_create_job", lambda: (_ for _ in ()).throw(OSError("no jobs")))
    s = PtySession([sys.executable, "-c", "import time; time.sleep(30)"], cwd=str(tmp_path))
    s.start()
    assert s.is_alive()
    s.kill()
    assert wait_for(lambda: not s.is_alive())


def test_job_assign_failure_is_not_fatal():
    job = jobs.ProcessJob()
    try:
        assert job.assign(4_000_000_000) is False  # no such process
    finally:
        job.close()
    job.close()  # closing twice is fine
    assert job.assign(os.getpid()) is False  # closed
