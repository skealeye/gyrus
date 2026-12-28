"""scripts/make_splash.py: the logo -> pre-rendered premultiplied BGRA files the splash loads."""

import importlib.util
import struct
import zlib
from pathlib import Path

import pytest

Image = pytest.importorskip("PIL.Image")

REPO = Path(__file__).absolute().parent.parent
spec = importlib.util.spec_from_file_location("make_splash", REPO / "scripts" / "make_splash.py")
make_splash = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_splash)


def read(path):
    data = path.read_bytes()
    assert data[:4] == b"GSPL"
    w, h = struct.unpack("<II", data[4:12])
    return w, h, zlib.decompress(data[16:])


def test_crops_scales_nearest_and_premultiplies(tmp_path):
    src = Image.new("RGBA", (10, 10), (0, 0, 0, 0))  # transparent margin around a 4x2 block
    for x in range(3, 7):
        for y in range(4, 6):
            src.putpixel((x, y), (200, 100, 50, 255) if x < 5 else (200, 100, 50, 128))
    src.save(tmp_path / "s.png")
    (path,) = make_splash.make_splash(tmp_path / "s.png", tmp_path / "out", heights=(4,))
    w, h, bgra = read(path)
    assert (w, h) == (8, 4) and len(bgra) == 8 * 4 * 4  # cropped to 4x2, doubled
    assert bgra[0:4] == bytes((50, 100, 200, 255))  # opaque pixel: B, G, R, A
    assert bgra[-4:] == bytes((25, 50, 100, 128))  # half alpha: colour halved (premultiplied)


def test_the_committed_art_matches_the_sizes_the_splash_picks():
    for h in make_splash.HEIGHTS:
        w, got, bgra = read(REPO / "assets" / "splash" / f"splash-{h}.bin")
        assert got == h and len(bgra) == w * h * 4
