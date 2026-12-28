import subprocess
import threading
from datetime import datetime
from pathlib import Path

from gyrus.capture.core import Region
from gyrus.capture.recbar import bar_position
from gyrus.capture.recorder import Recorder

NOW = datetime(2026, 11, 16, 9, 30, 5)
FFMPEG = Path("C:/ff/ffmpeg.exe")


class FakeStdin:
    def __init__(self, proc):
        self.proc, self.written = proc, b""

    def write(self, data):
        self.written += data

    def flush(self):
        if self.written.endswith(b"q"):
            self.proc.finish(0)


class FakeStderr:
    def __init__(self, proc):
        self.proc = proc

    def read(self):
        self.proc.exited.wait(5)
        return self.proc.err


class FakeProc:
    """A recording ffmpeg: writes its output file when told to quit with q, or fails with a code."""

    def __init__(self, argv, write_file=True):
        self.argv, self.write_file = argv, write_file
        self.exited, self.code, self.err, self.killed = threading.Event(), None, b"", False
        self.stdin, self.stderr = FakeStdin(self), FakeStderr(self)

    def finish(self, code, err=b""):
        if code == 0 and self.write_file:
            Path(self.argv[-1]).write_bytes(b"mp4")
        self.code, self.err = code, err
        self.exited.set()

    def kill(self):
        self.killed = True
        if not self.exited.is_set():
            Path(self.argv[-1]).write_bytes(b"partial")  # a killed ffmpeg leaves a half-written file
            self.finish(1)

    def wait(self, timeout=None):
        self.exited.wait(timeout if timeout is not None else 5)
        return self.code

    def poll(self):
        return self.code


class FakeProbe:
    """The one-frame test encode: exits with `code`, or hangs (raises TimeoutExpired from wait) when code is None."""

    def __init__(self, code):
        self.code, self.killed = code, False

    def wait(self, timeout=None):
        if self.code is None:
            raise subprocess.TimeoutExpired("ffmpeg", timeout)
        return self.code

    def kill(self):
        self.killed = True


class FakePopen:
    def __init__(self, probe_code=0):
        self.probe_code = probe_code
        self.calls, self.kwargs, self.procs, self.probes = [], [], [], []

    def __call__(self, argv, **kwargs):
        self.calls.append(argv)
        self.kwargs.append(kwargs)
        if "lavfi" in argv:
            probe = FakeProbe(self.probe_code)
            self.probes.append(probe)
            return probe
        proc = FakeProc(argv)
        self.procs.append(proc)
        return proc

    def recordings(self):
        return [c for c in self.calls if "gdigrab" in c]


class FakeChrome:
    made = []

    def __init__(self, region, on_stop):
        self.region, self.on_stop, self.closed = region, on_stop, False
        FakeChrome.made.append(self)

    def close(self):
        self.closed = True


class Done:
    def __init__(self):
        self.calls, self.event = [], threading.Event()

    def __call__(self, sid, path, error):
        self.calls.append((sid, path, error))
        self.event.set()


def make(tmp_path, popen=None, region=Region(-1920, -200, 921, 501), ffmpeg=FFMPEG):
    popen = popen or FakePopen()
    rec = Recorder(ffmpeg, popen=popen, select=lambda frozen_image=True: region, chrome=FakeChrome,
                   folder=tmp_path, now=lambda: NOW)
    return rec, popen


def test_start_runs_ffmpeg_with_even_region(tmp_path):
    rec, popen = make(tmp_path)
    assert rec.start("s1", Done()) == {"ok": True, "error": None}
    assert rec.sid == "s1"
    (argv,) = popen.recordings()
    assert argv[0] == str(FFMPEG)
    joined = " ".join(argv)
    assert "-offset_x -1920 -offset_y -200 -video_size 920x500 -i desktop" in joined
    assert "-c:v h264_mf" in joined
    assert argv[-1] == str(tmp_path / "rec-20261116-093005.mp4")
    kw = popen.kwargs[popen.calls.index(argv)]
    assert kw["stdin"] == subprocess.PIPE
    assert kw["creationflags"] & subprocess.CREATE_NO_WINDOW
    assert FakeChrome.made[-1].region == Region(-1920, -200, 920, 500)


def test_start_falls_back_to_mpeg4_when_h264_mf_test_encode_fails(tmp_path):
    rec, popen = make(tmp_path, popen=FakePopen(probe_code=1))
    rec.start("s1", Done())
    assert "-c:v mpeg4" in " ".join(popen.recordings()[0])


def test_probe_is_a_one_frame_h264_mf_test_encode(tmp_path):
    rec, popen = make(tmp_path)
    rec.start("s1", Done())
    (probe,) = [c for c in popen.calls if "lavfi" in c]
    assert "-c:v h264_mf" in " ".join(probe) and "-frames:v 1" in " ".join(probe)
    assert popen.kwargs[popen.calls.index(probe)]["creationflags"] & subprocess.CREATE_NO_WINDOW
    assert "-c:v h264_mf" in " ".join(popen.recordings()[0])


def test_hung_probe_is_killed_and_falls_back_to_mpeg4(tmp_path):
    rec, popen = make(tmp_path, popen=FakePopen(probe_code=None))
    rec.start("s1", Done())
    assert popen.probes[0].killed
    assert "-c:v mpeg4" in " ".join(popen.recordings()[0])


def test_probe_runs_at_construction_and_start_waits_for_it(tmp_path):
    release = threading.Event()

    class SlowPopen(FakePopen):
        def __call__(self, argv, **kwargs):
            if "lavfi" in argv:
                release.wait(5)
            return super().__call__(argv, **kwargs)

    popen = SlowPopen()
    rec, _ = make(tmp_path, popen=popen)
    started = threading.Event()
    result = []
    t = threading.Thread(target=lambda: (started.set(), result.append(rec.start("s1", Done()))))
    t.start()
    started.wait(5)
    assert popen.recordings() == [] and t.is_alive()  # start() is waiting for the probe
    release.set()
    t.join(5)
    assert result == [{"ok": True, "error": None}]


def test_encoder_probed_once(tmp_path):
    rec, popen = make(tmp_path)
    for _ in range(2):
        done = Done()
        rec.start("s1", done)
        rec.stop()
        assert done.event.wait(5)
    assert sum("lavfi" in c for c in popen.calls) == 1
    assert len(popen.recordings()) == 2


def test_second_start_refused(tmp_path):
    rec, popen = make(tmp_path)
    rec.start("s1", Done())
    assert rec.start("s2", Done()) == {"ok": False, "error": "busy"}
    assert len(popen.recordings()) == 1
    assert rec.sid == "s1"


def test_stop_writes_q_and_reports_path(tmp_path):
    rec, popen = make(tmp_path)
    done = Done()
    rec.start("s1", done)
    rec.stop()
    assert done.event.wait(5)
    assert popen.procs[0].stdin.written == b"q"
    path = tmp_path / "rec-20261116-093005.mp4"
    assert done.calls == [("s1", str(path), None)]
    assert path.read_bytes() == b"mp4"
    assert rec.sid is None
    assert FakeChrome.made[-1].closed


def test_stop_button_on_the_bar_stops(tmp_path):
    rec, popen = make(tmp_path)
    done = Done()
    rec.start("s1", done)
    FakeChrome.made[-1].on_stop()
    assert done.event.wait(5)
    assert done.calls[0][1] is not None


def test_time_limit_exit_reports_path(tmp_path):
    rec, popen = make(tmp_path)
    done = Done()
    rec.start("s1", done)
    popen.procs[0].finish(0)  # ffmpeg hit -t 120 on its own
    assert done.event.wait(5)
    assert done.calls == [("s1", str(tmp_path / "rec-20261116-093005.mp4"), None)]


def test_cancel_deletes_file(tmp_path):
    rec, popen = make(tmp_path)
    done = Done()
    rec.start("s1", done)
    rec.cancel("s1")
    assert popen.procs[0].killed
    assert list(tmp_path.iterdir()) == []
    assert not done.event.wait(0.2)
    assert done.calls == []
    assert rec.sid is None
    assert FakeChrome.made[-1].closed


def test_cancel_other_sid_is_ignored(tmp_path):
    rec, popen = make(tmp_path)
    rec.start("s1", Done())
    rec.cancel("s2")
    assert not popen.procs[0].killed
    assert rec.sid == "s1"


def test_ffmpeg_failure_reports_error(tmp_path):
    rec, popen = make(tmp_path)
    done = Done()
    rec.start("s1", done)
    popen.procs[0].finish(1, b"Could not find video device")
    assert done.event.wait(5)
    assert done.calls == [("s1", None, "Recording failed")]
    assert list(tmp_path.iterdir()) == []
    assert rec.sid is None


def test_empty_file_reports_error(tmp_path):
    rec, popen = make(tmp_path)
    done = Done()
    rec.start("s1", done)
    proc = popen.procs[0]
    Path(proc.argv[-1]).write_bytes(b"")
    proc.write_file = False
    proc.finish(0)
    assert done.event.wait(5)
    assert done.calls == [("s1", None, "Recording failed")]


def test_popen_error_reports_failure(tmp_path):
    def popen(argv, **kwargs):
        if "lavfi" in argv:
            return FakeProbe(0)
        raise OSError("bad exe")

    rec, _ = make(tmp_path, popen=popen)
    assert rec.start("s1", Done()) == {"ok": False, "error": "Recording failed"}
    assert rec.sid is None
    assert list(tmp_path.iterdir()) == []


def test_no_ffmpeg(tmp_path):
    rec, popen = make(tmp_path, ffmpeg=None)
    assert rec.start("s1", Done()) == {"ok": False, "error": "no-ffmpeg"}
    assert popen.calls == []


def test_selection_cancelled(tmp_path):
    picks = iter([None, Region(0, 0, 100, 100)])
    popen = FakePopen()
    rec = Recorder(FFMPEG, popen=popen, select=lambda frozen_image=True: next(picks), chrome=FakeChrome,
                   folder=tmp_path, now=lambda: NOW)
    assert rec.start("s1", Done()) == {"ok": False, "error": "cancelled"}
    assert popen.recordings() == []
    assert rec.sid is None
    assert rec.start("s1", Done())["ok"]  # free again


def test_select_asks_for_live_overlay(tmp_path):
    seen = []
    rec = Recorder(FFMPEG, popen=FakePopen(), select=lambda frozen_image=True: seen.append(frozen_image),
                   chrome=FakeChrome, folder=tmp_path, now=lambda: NOW)
    rec.start("s1", Done())
    assert seen == [False]


def test_session_closed_during_selection(tmp_path):
    popen = FakePopen()
    holder = {}

    def select(frozen_image=True):
        holder["rec"].cancel("s1")  # the tile closed while the overlay was up
        return Region(0, 0, 100, 100)

    rec = Recorder(FFMPEG, popen=popen, select=select, chrome=FakeChrome, folder=tmp_path, now=lambda: NOW)
    holder["rec"] = rec
    assert rec.start("s1", Done()) == {"ok": False, "error": "cancelled"}
    assert popen.recordings() == []


# --- bar placement --------------------------------------------------------------------------------------------

MON1 = Region(0, 0, 1920, 1080)
MON2 = Region(1920, 0, 1920, 1080)
BAR_W, BAR_H = 150, 34


def test_bar_below_region_when_room():
    x, y = bar_position(Region(100, 100, 400, 300), [MON1], BAR_W, BAR_H)
    assert y >= 100 + 300 + 2  # clear of the region and its outline
    assert y + BAR_H <= 1080
    assert x + BAR_W == 100 + 400  # right-aligned under the region


def test_bar_above_region_touching_bottom():
    x, y = bar_position(Region(100, 700, 400, 380), [MON1], BAR_W, BAR_H)
    assert y + BAR_H <= 700 - 2
    assert y >= 0


def test_bar_on_other_monitor_when_region_fills_monitor_1():
    x, y = bar_position(MON1, [MON1, MON2], BAR_W, BAR_H)
    assert MON2.x <= x and x + BAR_W <= MON2.x + MON2.w
    assert MON2.y <= y and y + BAR_H <= MON2.y + MON2.h


def test_bar_inside_top_right_on_single_full_monitor():
    x, y = bar_position(MON1, [MON1], BAR_W, BAR_H)
    assert 1920 - 40 <= x + BAR_W <= 1920
    assert 0 <= y <= 40


def test_bar_clamped_to_monitor_when_region_left_edge():
    x, y = bar_position(Region(-1440, 100, 50, 50), [Region(-1440, -165, 1440, 2560), MON1], BAR_W, BAR_H)
    assert x == -1440  # kept on the region's monitor rather than hanging off its left edge
    assert y >= 152
