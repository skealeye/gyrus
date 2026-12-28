"""One child process running inside a Windows pseudo-console (ConPTY)."""

import os
import queue
import shutil
import threading
import time

from winpty import PTY, PtyProcess

from gyrus.claude_detect import is_cmd_wrapped, locate_claude, to_cmdline
from gyrus.pty.console import ensure_windowless_console
from gyrus.pty.jobs import ProcessJob


DRAIN_LIMIT = 15.0  # seconds to keep reading after exit if EOF never arrives
# winpty only reports EOF ~5 s after the child dies, though every byte is out within ~200 ms. So once the
# process is dead, the session counts as drained after this long with no new output (and nothing queued).
QUIET_AFTER_EXIT = 0.3
# Backpressure: with this much output queued and unread (a stalled UI), the reader thread stops reading, so ConPTY
# fills up and the child blocks on its own writes, instead of the queue growing without bound.
MAX_QUEUED_BYTES = 8 * 1024 * 1024
FULL_RECHECK = 0.1  # a waiting reader looks again this often (a read or a kill also wakes it at once)


def resolve_claude() -> str | None:
    found = locate_claude()
    return str(found) if found else None


def _spawn_raw(exe: str, cmdline: str, cwd: str, env: dict | None, dimensions: tuple[int, int]) -> PtyProcess:
    """PtyProcess.spawn with a ready-made command line (it would quote cmd's outer quote pair again)."""
    env = env or os.environ
    proc = PTY(dimensions[1], dimensions[0])
    block = chr(0).join(f"{k}={v}" for k, v in env.items()) + chr(0)
    proc.spawn(exe, cwd=cwd or os.getcwd(), env=block, cmdline=cmdline)
    inst = PtyProcess(proc)
    inst._winsize = dimensions
    inst.argv = [exe]
    return inst


class PtySession:
    def __init__(self, argv: list[str], cwd: str, cols: int = 120, rows: int = 32, env: dict | None = None):
        self.argv = list(argv)
        self.cwd = cwd
        self.cols = cols
        self.rows = rows
        self.env = env
        self.exit_code: int | None = None
        self._proc: PtyProcess | None = None
        self._job: ProcessJob | None = None  # the child's whole process tree: ends with kill(), or with Gyrus
        self._out: queue.Queue[bytes] = queue.Queue()
        self._space = threading.Condition()  # guards _queued and _closing; signalled when output is read or on kill
        self._queued = 0  # bytes in _out
        self._closing = False  # kill() was called: the reader no longer waits for room
        self._reader: threading.Thread | None = None
        self._exited_at: float | None = None
        self._last_data_at = 0.0  # monotonic time the reader thread last queued output

    def start(self) -> None:
        exe = shutil.which(self.argv[0])
        if exe is None:
            raise FileNotFoundError(f"executable not found: {self.argv[0]}")
        ensure_windowless_console()  # else pywinpty flashes a white console window over the app (console.py)
        if is_cmd_wrapped(self.argv):
            self._proc = _spawn_raw(exe, to_cmdline(self.argv), self.cwd, self.env, (self.rows, self.cols))
        else:
            self._proc = PtyProcess.spawn([exe, *self.argv[1:]], cwd=self.cwd, env=self.env,
                                          dimensions=(self.rows, self.cols))
        self._job = ProcessJob()  # right after the spawn: what the child starts from now on is in it too
        if getattr(self._proc, "pid", None):
            self._job.assign(self._proc.pid)
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()

    def _pump(self) -> None:
        # PtyProcess.read returns whole UTF-8 characters, so re-encoding never splits a code point.
        while True:
            try:
                data = self._proc.read(4096)
            except EOFError:
                break
            except Exception:
                break
            if data:
                raw = data.encode("utf-8")
                with self._space:
                    while self._queued >= MAX_QUEUED_BYTES and not self._closing:
                        self._space.wait(FULL_RECHECK)
                    self._queued += len(raw)
                self._last_data_at = time.monotonic()  # before the put: finished() sees the queue non-empty
                self._out.put(raw)

    def read(self, timeout: float = 0.05) -> bytes:
        chunks = []
        try:
            chunks.append(self._out.get(timeout=timeout))
            while True:
                chunks.append(self._out.get_nowait())
        except queue.Empty:
            pass
        out = b"".join(chunks)
        if out:
            with self._space:
                self._queued = max(0, self._queued - len(out))
                self._space.notify_all()
        return out

    def write(self, data: str) -> None:
        self._proc.write(data)

    def resize(self, cols: int, rows: int) -> None:
        self.cols, self.rows = cols, rows
        self._proc.setwinsize(rows, cols)

    def is_alive(self) -> bool:
        if self._proc is None:
            return False
        alive = self._proc.isalive()
        if not alive and self.exit_code is None:
            self.exit_code = self._proc.exitstatus
        return alive

    def finished(self) -> bool:
        """True once the process has exited and all of its output has been read.

        ConPTY keeps delivering output for a while after the child exits, so exit alone is not enough.
        winpty's EOF only follows ~5 s later, so a dead process whose output has been quiet for
        QUIET_AFTER_EXIT also counts; DRAIN_LIMIT caps the wait in case neither happens.
        """
        if self.is_alive():
            return False
        if self._exited_at is None:
            self._exited_at = time.monotonic()
        if not self._out.empty():
            return False
        now = time.monotonic()
        quiet = now - max(self._exited_at, self._last_data_at) > QUIET_AFTER_EXIT
        return quiet or not self._reader.is_alive() or now - self._exited_at > DRAIN_LIMIT

    def kill(self) -> None:
        with self._space:  # a reader waiting for room must not outlive the process it reads
            self._closing = True
            self._space.notify_all()
        try:
            if self._proc is not None and self._proc.isalive():
                try:
                    self._proc.terminate(force=True)
                except OSError:  # "Access is denied" when it exited between the check and the kill
                    if self._proc.isalive():
                        raise
        finally:
            if self._job is not None:  # the child's detached descendants (MCP servers, dev servers) too
                self._job.terminate()
                self._job.close()
