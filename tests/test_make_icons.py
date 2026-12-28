"""scripts/make_icons.py: one source PNG -> the .ico, the web PNGs and the title-bar PNG."""

import subprocess
import sys
from pathlib import Path

import pytest

Image = pytest.importorskip("PIL.Image")

REPO = Path(__file__).absolute().parent.parent
SCRIPT = REPO / "scripts" / "make_icons.py"
FIXTURE = REPO / "tests" / "fixtures" / "icon_source.png"


def test_make_icons_sizes(tmp_path):
    subprocess.run([sys.executable, str(SCRIPT), str(FIXTURE), str(tmp_path)], check=True)
    with Image.open(tmp_path / "gyrus.ico") as ico:
        assert set(ico.ico.sizes()) == {(s, s) for s in (16, 24, 32, 48, 64, 256)}
    for size in (16, 32, 64, 256):
        with Image.open(tmp_path / f"icon-{size}.png") as png:
            assert png.size == (size, size)
    with Image.open(tmp_path / "titlebar.png") as bar:
        assert bar.size == (48, 48)
