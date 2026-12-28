"""Region screen recordings: pick an area, run ffmpeg's gdigrab on it, report the MP4 when ffmpeg exits."""
import logging
import subprocess
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable

from gyrus.capture.core import capture_dir, even_region, ffmpeg_argv, new_capture_path
from gyrus.capture.overlay import select_region
from gyrus.capture.recbar import RecChrome

log = logging.getLogger(__name__)

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
_STOP_GRACE_S = 15  # after q, an ffmpeg still running this long is killed (the recording then fails)
_PROBE_TIMEOUT_S = 15
FAILED = "Recording failed"

OnDone = Callable[[str, str | None, str | None], None]


class _Recording:
    def __init__(self, sid: str, path: Path, proc, on_done: OnDone):
        self.sid, self.path, self.proc, self.on_done = sid, path, proc, on_done
        self.chrome = None
        self.cancelled = False
        self.watcher: threading.Thread | None = None


class Recorder:
    """One recording at a time for the whole app.

    start() blocks while the user drags the area, then returns once ffmpeg runs. A watcher thread waits for ffmpeg
    to exit (Stop, the bar's Stop button, or the -t limit) and calls on_done(sid, path, None), or
    on_done(sid, None, "Recording failed"). cancel() discards the recording without calling on_done.
    """

    def __init__(self, ffmpeg: Path | None, popen=subprocess.Popen, select=select_region, chrome=RecChrome,
                 folder: Path | None = None, now: Callable[[], datetime] = datetime.now):
        self._ffmpeg, self._popen, self._select, self._chrome = ffmpeg, popen, select, chrome
        self._folder, self._now = folder, now
        self._lock = threading.Lock()
        self._rec: _Recording | None = None
        self._picking: str | None = None  # sid whose area is being picked
        self._pick_cancelled = False
        self._encoder: str | None = None
        self.sid: str | None = None
        self._probe: threading.Thread | None = None
        if ffmpeg is not None:  # find the encoder now, so the first record click doesn't wait for it
            self._probe = threading.Thread(target=self._pick_encoder_now, name="gyrus-enc-probe", daemon=True)
            self._probe.start()

    def start(self, sid: str, on_done: OnDone) -> dict:
        if self._ffmpeg is None:
            return {"ok": False, "error": "no-ffmpeg"}
        with self._lock:
            if self._rec is not None or self._picking is not None:
                return {"ok": False, "error": "busy"}
            self._picking, self._pick_cancelled = sid, False
        try:
            return self._start(sid, on_done)
        finally:
            with self._lock:
                self._picking = None

    def _start(self, sid: str, on_done: OnDone) -> dict:
        encoder = self._pick_encoder()
        try:
            region = self._select(frozen_image=False)
        except Exception:
            log.exception("recording: region selection failed")
            region = None
        region = even_region(region) if region is not None else None
        with self._lock:
            if region is None or self._pick_cancelled:
                return {"ok": False, "error": "cancelled"}
        path = new_capture_path("rec", self._now(), capture_dir(self._folder))
        try:
            proc = self._popen(ffmpeg_argv(self._ffmpeg, region, path, encoder=encoder),
                               stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                               creationflags=_NO_WINDOW)
        except Exception:
            log.exception("recording: ffmpeg did not start")
            _unlink(path)
            return {"ok": False, "error": FAILED}
        rec = _Recording(sid, path, proc, on_done)
        with self._lock:
            cancelled = self._pick_cancelled  # the session closed while ffmpeg was starting
            if not cancelled:
                self._rec, self.sid = rec, sid
        if cancelled:
            _kill(proc)
            proc.wait()
            _unlink(path)
            return {"ok": False, "error": "cancelled"}
        try:
            rec.chrome = self._chrome(region, self.stop)
        except Exception:  # the recording still works; Stop on the session's top bar ends it
            log.exception("recording: outline and stop bar failed")
        rec.watcher = threading.Thread(target=self._watch, args=(rec,), name="gyrus-rec-watch", daemon=True)
        rec.watcher.start()
        return {"ok": True, "error": None}

    def stop(self) -> None:
        with self._lock:
            rec = self._rec
        if rec is None:
            return
        try:
            rec.proc.stdin.write(b"q")
            rec.proc.stdin.flush()
        except (OSError, ValueError):  # ffmpeg already gone; the watcher reports
            pass
        timer = threading.Timer(_STOP_GRACE_S, self._kill_if_running, args=(rec,))
        timer.daemon = True
        timer.start()

    def cancel(self, sid: str) -> None:
        with self._lock:
            if self._picking == sid:
                self._pick_cancelled = True
            rec = self._rec
            if rec is None or rec.sid != sid:
                return
            rec.cancelled = True
        _kill(rec.proc)
        if rec.watcher is not None:
            rec.watcher.join(10)

    def _kill_if_running(self, rec: _Recording) -> None:
        with self._lock:
            running = self._rec is rec
        if running:
            log.warning("recording: ffmpeg ignored q; killing it")
            _kill(rec.proc)

    def _pick_encoder(self) -> str:
        probe = self._probe
        if probe is not None:
            probe.join()
        return self._encoder or self._pick_encoder_now()

    def _pick_encoder_now(self) -> str:
        """h264_mf when a one-frame test encode with it works (it is compiled in on every build, but needs Media
        Foundation at run time), else mpeg4. A probe that could not run is not cached: try again next time."""
        proc = None
        try:
            proc = self._popen([str(self._ffmpeg), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                                "color=s=64x64:d=0.1", "-frames:v", "1", "-c:v", "h264_mf", "-f", "null", "-"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=_NO_WINDOW)
            code = proc.wait(timeout=_PROBE_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            log.warning("recording: encoder probe timed out")
            if proc is not None:
                _kill(proc)
            return "mpeg4"
        except Exception:
            log.exception("recording: encoder probe failed")
            return "mpeg4"
        self._encoder = "h264_mf" if code == 0 else "mpeg4"
        return self._encoder

    def _watch(self, rec: _Recording) -> None:
        err = b""
        try:
            if rec.proc.stderr is not None:
                err = rec.proc.stderr.read() or b""
        except Exception:
            pass
        code = rec.proc.wait()
        if rec.chrome is not None:
            try:
                rec.chrome.close()
            except Exception:
                log.exception("recording: closing the stop bar failed")
        with self._lock:
            if self._rec is rec:
                self._rec, self.sid = None, None
        if rec.cancelled:
            _unlink(rec.path)
            return
        try:
            size = rec.path.stat().st_size
        except OSError:
            size = 0
        if code != 0 or size == 0:
            log.error("recording failed: exit %s, %d bytes, %s", code, size, err.decode(errors="replace")[-2000:])
            _unlink(rec.path)
            path, error = None, FAILED
        else:
            path, error = str(rec.path), None
        try:
            rec.on_done(rec.sid, path, error)
        except Exception:
            log.exception("recording: on_done failed")


def _kill(proc) -> None:
    try:
        proc.kill()
    except OSError:
        pass


def _unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        log.warning("recording: could not delete %s", path)
