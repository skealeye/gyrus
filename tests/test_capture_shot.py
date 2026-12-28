from datetime import datetime
from pathlib import Path

import pytest

from gyrus.capture.core import Region, crop_box
from gyrus.capture.shot import FrozenScreen, take_screenshot

NOW = datetime(2026, 11, 16, 9, 30, 5)


def test_take_screenshot_saves_and_returns_path(tmp_path):
    grabbed = []

    def grab(r, out):
        grabbed.append(r)
        Path(out).write_bytes(b"png")

    path = take_screenshot(select=lambda: Region(0, 0, 10, 10), grab=grab, folder=tmp_path, now=lambda: NOW)
    assert path is not None
    assert Path(path).parent == tmp_path
    assert Path(path).name == "shot-20261116-093005.png"
    assert Path(path).read_bytes() == b"png"
    assert grabbed == [Region(0, 0, 10, 10)]


def test_take_screenshot_cancel_returns_none(tmp_path):
    def grab(r, out):
        raise AssertionError("grab must not run on cancel")

    assert take_screenshot(select=lambda: None, grab=grab, folder=tmp_path, now=lambda: NOW) is None
    assert list(tmp_path.iterdir()) == []


def test_take_screenshot_grab_error_returns_none_and_no_file(tmp_path):
    def grab(r, out):
        Path(out).write_bytes(b"half")
        raise OSError("screen gone")

    assert take_screenshot(select=lambda: Region(0, 0, 10, 10), grab=grab, folder=tmp_path, now=lambda: NOW) is None
    assert list(tmp_path.iterdir()) == []


def test_take_screenshot_select_error_returns_none(tmp_path):
    def select():
        raise RuntimeError("overlay failed")

    assert take_screenshot(select=select, grab=lambda r, out: None, folder=tmp_path, now=lambda: NOW) is None


def test_crop_box_maps_screen_to_frozen_image_with_negative_origin():
    # virtual screen starts at (-1440, -165); the image's (0, 0) is that screen point
    assert crop_box(Region(-1340, 35, 440, 265), (-1440, -165), (6560, 2560)) == Region(100, 200, 440, 265)
    assert crop_box(Region(0, 0, 10, 10), (-1440, -165), (6560, 2560)) == Region(1440, 165, 10, 10)


def test_crop_box_clips_to_image_and_rejects_off_image():
    assert crop_box(Region(-20, -20, 30, 30), (0, 0), (100, 50)) == Region(0, 0, 10, 10)
    assert crop_box(Region(90, 40, 30, 30), (0, 0), (100, 50)) == Region(90, 40, 10, 10)
    assert crop_box(Region(200, 0, 10, 10), (0, 0), (100, 50)) is None


def test_frozen_screen_cancel_keeps_nothing():
    frozen = FrozenScreen(select=lambda: None)
    assert frozen.select() is None
    with pytest.raises(RuntimeError):
        frozen.save_png(Region(0, 0, 4, 4), "unused.png")


def test_take_screenshot_crops_png_from_frozen_image(tmp_path, monkeypatch):
    pytest.importorskip("clr")
    from gyrus.capture.overlay import load_winforms
    load_winforms()
    from System.Drawing import Bitmap, Color

    # a frozen virtual screen 30x20 whose top-left is the screen point (-10, -5); one red pixel at image (3, 4)
    snapshot = Bitmap(30, 20)
    snapshot.SetPixel(3, 4, Color.Red)
    picked = (Region(-8, -3, 5, 6), snapshot, (-10, -5))  # image box (2, 2, 5, 6) holds the red pixel at (1, 2)
    monkeypatch.setattr("gyrus.capture.shot.select_frozen", lambda: picked)

    path = take_screenshot(folder=tmp_path, now=lambda: NOW)
    assert path is not None
    png = Bitmap(path)
    try:
        assert (png.Width, png.Height) == (5, 6)
        assert png.GetPixel(1, 2).ToArgb() == Color.Red.ToArgb()
        assert png.GetPixel(0, 0).ToArgb() != Color.Red.ToArgb()
    finally:
        png.Dispose()
