import os
from datetime import datetime
from pathlib import Path

from gyrus.capture.core import (
    Region, capture_dir, even_region, ffmpeg_argv, find_ffmpeg,
    new_capture_path, prune_captures, region_from_drag,
)


def test_region_from_drag_normalizes():
    assert region_from_drag(10, 20, 5, 8) == Region(5, 8, 5, 12)


def test_negative_origin():
    assert region_from_drag(-1920, -200, -1000, 300) == Region(-1920, -200, 920, 500)


def test_tiny_drag_is_cancel():
    assert region_from_drag(0, 0, 3, 40) is None


def test_even_region():
    assert even_region(Region(0, 0, 101, 51)) == Region(0, 0, 100, 50)
    assert even_region(Region(0, 0, 1, 50)) is None


def test_ffmpeg_argv(tmp_path):
    out = tmp_path / "rec.mp4"
    argv = ffmpeg_argv(Path("ffmpeg.exe"), Region(-1920, -200, 920, 500), out)
    seqs = [
        ["-f", "gdigrab", "-framerate", "30", "-offset_x", "-1920", "-offset_y", "-200",
         "-video_size", "920x500", "-i", "desktop"],
        ["-t", "120"], ["-c:v", "h264_mf"], ["-b:v", "4M"], ["-pix_fmt", "yuv420p"],
        ["-movflags", "+faststart"], ["-an"],
    ]
    pos = 0
    for seq in seqs:
        i = next(k for k in range(pos, len(argv)) if argv[k:k + len(seq)] == seq)
        pos = i + len(seq)
    assert argv[-1] == str(out)
    assert "-y" in argv


def test_new_capture_path_names(tmp_path):
    now = datetime(2026, 11, 16, 9, 5, 3)
    first = new_capture_path("shot", now, tmp_path)
    assert first.name == "shot-20261116-090503.png"
    first.touch()
    assert new_capture_path("shot", now, tmp_path).name == "shot-20261116-090503-2.png"


def test_capture_dir_creates(tmp_path):
    assert capture_dir(tmp_path / "x").is_dir()


def test_prune_captures(tmp_path):
    old, new = tmp_path / "old.png", tmp_path / "new.png"
    old.touch()
    new.touch()
    now = 1_000_000_000.0
    os.utime(old, (now - 8 * 86400,) * 2)
    os.utime(new, (now - 86400,) * 2)
    assert prune_captures(tmp_path, now) == 1
    assert not old.exists() and new.exists()
    assert prune_captures(tmp_path / "missing", now) == 0


def test_find_ffmpeg_frozen_and_dev(tmp_path):
    assert find_ffmpeg(True, tmp_path) is None
    exe = tmp_path / "ffmpeg" / "ffmpeg.exe"
    exe.parent.mkdir()
    exe.touch()
    assert find_ffmpeg(True, tmp_path) == exe
    assert find_ffmpeg(False, tmp_path, which=lambda n: "C:/bin/ffmpeg.exe") == Path("C:/bin/ffmpeg.exe")
    assert find_ffmpeg(False, tmp_path, which=lambda n: None) is None
