"""Write packaging/THIRD-PARTY-NOTICES.txt: the licenses of everything the Gyrus bundle ships.

    .venv\\Scripts\\python packaging\\notices.py [output]

Sources: the bundled Python packages (importlib.metadata, walking the app's runtime requirements), the Python
runtime itself, the PyInstaller bootloader inside the exes, the web UI's production npm dependencies (from
web/node_modules), and the two OFL font licenses (web/public/fonts/*-OFL.txt). build.ps1 runs it before Inno Setup.
"""

import importlib.metadata as md
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from packaging.requirements import Requirement

ROOT = Path(__file__).parent.parent
# the app's runtime requirements (pyproject.toml), plus PyInstaller, whose bootloader is in every exe
PY_ROOTS = ["pywebview", "pywinpty", "websockets", "pyinstaller"]
PY_NO_WALK = {"pyinstaller"}  # build tool: only its bootloader ships, not its own requirements
FFMPEG_LICENSE = ROOT / "build" / "ffmpeg" / "LICENSE.txt"  # extracted by build.ps1
FFMPEG_GPL = ROOT / "build" / "ffmpeg" / "COPYING.GPLv3"  # fetched by build.ps1 (LGPLv3 supplements the GPLv3)
FFMPEG_VERSION = "n9.0.2 (BtbN LGPL build)"  # keep in step with the pin at the top of build.ps1
FFMPEG_SOURCE = ("Corresponding source: https://github.com/FFmpeg/FFmpeg (commit n9.0.2-57-gd838f9f9ae); "
                 "build scripts: https://github.com/BtbN/FFmpeg-Builds")
LICENSE_HINTS = ("LICEN", "COPYING", "NOTICE", "AUTHORS")


@dataclass
class Entry:
    name: str
    version: str
    license: str
    texts: list[tuple[str, str]] = field(default_factory=list)  # (file name, text)


def _clean(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip("\n")


def _py_license(dist: md.Distribution) -> str:
    meta = dist.metadata
    expr = meta.get("License-Expression")
    if expr:
        return expr.strip()
    lic = (meta.get("License") or "").strip()
    if lic and "\n" not in lic and len(lic) <= 200:
        return lic
    classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    if classifiers:
        return ", ".join(classifiers)
    if lic:
        return lic.splitlines()[0].strip()
    return _first_line(_py_texts(dist))


def _first_line(texts: list[tuple[str, str]]) -> str:
    """No license in the metadata: the license file's title line (e.g. "MIT License") when it has one."""
    for _, text in texts:
        line = next((l.strip() for l in text.splitlines() if l.strip()), "")
        if line and len(line) <= 60 and "copyright" not in line.lower():
            return line
    return "see the license text"


def _py_texts(dist: md.Distribution) -> list[tuple[str, str]]:
    texts = []
    for f in dist.files or []:
        if ".dist-info" in str(f) and any(h in f.name.upper() for h in LICENSE_HINTS):
            path = Path(dist.locate_file(f))
            if path.is_file():
                texts.append((f.name, _clean(path.read_text(encoding="utf-8", errors="replace"))))
    return sorted(texts)


def _canon(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


def python_entries(roots: list[str], find: Callable[[str], Optional[md.Distribution]],
                   no_walk: set[str] = frozenset()) -> list[Entry]:
    """The roots and their runtime requirements (markers evaluated for this platform, no extras), sorted by name."""
    seen: dict[str, Entry] = {}
    todo = list(roots)
    while todo:
        name = todo.pop()
        if _canon(name) in seen:
            continue
        dist = find(name)
        if dist is None:
            continue
        seen[_canon(name)] = Entry(dist.metadata["Name"], dist.version, _py_license(dist), _py_texts(dist))
        if _canon(name) in no_walk:
            continue
        for spec in dist.requires or []:
            req = Requirement(spec)
            if req.marker is None or req.marker.evaluate({"extra": ""}):
                todo.append(req.name)
    return sorted(seen.values(), key=lambda e: e.name.lower())


def _npm_texts(pkg_dir: Path) -> list[tuple[str, str]]:
    return sorted((p.name, _clean(p.read_text(encoding="utf-8", errors="replace")))
                  for p in pkg_dir.iterdir() if p.is_file() and any(h in p.name.upper() for h in LICENSE_HINTS))


def npm_entries(web_dir: Path) -> list[Entry]:
    """web/package.json's dependencies (not devDependencies) and theirs, from node_modules, sorted by name."""
    top = json.loads((web_dir / "package.json").read_text(encoding="utf-8"))
    nm = web_dir / "node_modules"
    seen: dict[str, Entry] = {}
    todo = list((top.get("dependencies") or {}).keys())
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        pkg_dir = nm / name
        if not (pkg_dir / "package.json").is_file():
            raise FileNotFoundError(f"{name} is not in {nm} (run npm ci in web)")
        data = json.loads((pkg_dir / "package.json").read_text(encoding="utf-8"))
        texts = _npm_texts(pkg_dir)
        lic = data.get("license") or _first_line(texts)
        if isinstance(lic, dict):
            lic = lic.get("type") or _first_line(texts)
        seen[name] = Entry(name, data.get("version", "?"), lic, texts)
        todo.extend((data.get("dependencies") or {}).keys())
    return sorted(seen.values(), key=lambda e: e.name.lower())


def font_entries(fonts_dir: Path) -> list[Entry]:
    return [Entry(p.name[: -len("-OFL.txt")], "", "OFL-1.1", [(p.name, _clean(p.read_text(encoding="utf-8")))])
            for p in sorted(fonts_dir.glob("*-OFL.txt"))]


def python_runtime_entry() -> Entry:
    lic = Path(sys.base_prefix) / "LICENSE.txt"
    texts = [("LICENSE.txt", _clean(lic.read_text(encoding="utf-8", errors="replace")))] if lic.is_file() else []
    return Entry("Python", sys.version.split()[0], "PSF-2.0 (and the third-party licenses listed in it)", texts)


def ffmpeg_entry(license_file: Path, gpl_file: Path) -> Entry:
    """The bundled ffmpeg.exe (screen recording): an LGPLv3 build (--enable-version3, no GPL parts). Ships the LGPLv3
    from the downloaded zip, the GPLv3 it supplements, and where the source is."""
    texts = [(f.name, _clean(f.read_text(encoding="utf-8", errors="replace"))) for f in (license_file, gpl_file)]
    return Entry("FFmpeg", FFMPEG_VERSION, "LGPL-3.0-or-later", [("Source", FFMPEG_SOURCE)] + texts)


def render(entries: list[Entry]) -> str:
    rule = "=" * 78
    out = ["Gyrus third-party notices",
           "",
           "Gyrus includes the software listed below. Each part is the work of its own authors and is used",
           "under its own license, reproduced here. Gyrus itself is not open source (see LICENSE.txt).",
           ""]
    for e in entries:
        out += [rule, f"{e.name} {e.version}".rstrip(), f"License: {e.license}", rule, ""]
        for fname, text in e.texts:
            out += [f"--- {fname} ---", text, ""]
    return "\n".join(out).rstrip("\n") + "\n"


def collect() -> list[Entry]:
    def find(name):
        try:
            return md.distribution(name)
        except md.PackageNotFoundError:
            return None
    py = python_entries(PY_ROOTS, find, no_walk={_canon(n) for n in PY_NO_WALK})
    missing = [r for r in PY_ROOTS if _canon(r) not in {_canon(e.name) for e in py}]
    if missing:
        raise RuntimeError(f"not installed in this Python: {', '.join(missing)}")
    return ([python_runtime_entry()] + py + npm_entries(ROOT / "web")
            + font_entries(ROOT / "web" / "public" / "fonts") + [ffmpeg_entry(FFMPEG_LICENSE, FFMPEG_GPL)])


def main(argv: list[str]) -> int:
    out = Path(argv[0]) if argv else Path(__file__).parent / "THIRD-PARTY-NOTICES.txt"
    entries = collect()
    out.write_text(render(entries), encoding="utf-8", newline="\r\n")
    print(f"{out}: {len(entries)} components")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
