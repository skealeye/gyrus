"""packaging/notices.py: THIRD-PARTY-NOTICES.txt from package metadata, npm licenses and the font licenses."""

import importlib.metadata as md
import importlib.util
import json
from pathlib import Path

_spec = importlib.util.spec_from_file_location("notices", Path(__file__).parent.parent / "packaging" / "notices.py")
notices = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(notices)


def _dist(site: Path, name: str, version: str, headers: list[str], files: dict[str, str]) -> None:
    info = site / f"{name}-{version}.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text("\n".join(["Metadata-Version: 2.4", f"Name: {name}", f"Version: {version}"]
                                             + headers) + "\n", encoding="utf-8")
    record = []
    for rel, text in files.items():
        (site / rel).parent.mkdir(parents=True, exist_ok=True)
        (site / rel).write_text(text, encoding="utf-8", newline="")
        record.append(f"{rel},,")
    record.append(f"{name}-{version}.dist-info/METADATA,,")
    (info / "RECORD").write_text("\n".join(record) + "\n", encoding="utf-8")


def _pkg(nm: Path, name: str, data: dict, files: dict[str, str] = {}) -> None:
    d = nm / name
    d.mkdir(parents=True)
    (d / "package.json").write_text(json.dumps({"name": name, **data}), encoding="utf-8")
    for rel, text in files.items():
        (d / rel).write_text(text, encoding="utf-8")


def _fixture(tmp_path):
    site = tmp_path / "site"
    _dist(site, "alpha", "1.0", ["License-Expression: MIT", "Requires-Dist: beta",
                                 'Requires-Dist: gamma; extra == "dev"',
                                 'Requires-Dist: delta; sys_platform == "nonexistent"'],
          {"alpha-1.0.dist-info/licenses/LICENSE": "Alpha license text\r\nline two"})
    _dist(site, "beta", "2.0", ["Classifier: License :: OSI Approved :: BSD License"], {})
    _dist(site, "gamma", "3.0", ["License: GPL"], {})
    web = tmp_path / "web"
    web.mkdir()
    (web / "package.json").write_text(json.dumps({"dependencies": {"xpkg": "^1"}, "devDependencies": {"zpkg": "1"}}))
    nm = web / "node_modules"
    _pkg(nm, "xpkg", {"version": "1.2.3", "license": "MIT", "dependencies": {"@s/ypkg": "^2"}},
         {"LICENSE": "X license text"})
    _pkg(nm, "@s/ypkg", {"version": "2.0.0", "license": "ISC"}, {"LICENSE.md": "Y license text"})
    _pkg(nm, "zpkg", {"version": "9.9.9", "license": "WTFPL"}, {"LICENSE": "Z license"})
    fonts = tmp_path / "fonts"
    fonts.mkdir()
    (fonts / "Foo-OFL.txt").write_text("SIL Open Font License for Foo", encoding="utf-8")
    find = lambda name: next(iter(md.distributions(name=name, path=[str(site)])), None)
    return find, web, fonts


def test_ffmpeg_entry_is_lgplv3_with_gplv3_and_source_pointer(tmp_path):
    lic = tmp_path / "LICENSE.txt"
    lic.write_text("GNU LESSER GENERAL PUBLIC LICENSE\r\nVersion 3", encoding="utf-8", newline="")
    gpl = tmp_path / "COPYING.GPLv3"
    gpl.write_text("GNU GENERAL PUBLIC LICENSE\nVersion 3", encoding="utf-8")
    e = notices.ffmpeg_entry(lic, gpl)
    assert (e.name, e.version) == ("FFmpeg", notices.FFMPEG_VERSION) and e.license == "LGPL-3.0-or-later"
    (src_name, src), lgpl, gplv3 = e.texts
    assert src_name == "Source" and "https://github.com/FFmpeg/FFmpeg" in src and "n9.0.2-57-gd838f9f9ae" in src
    assert "https://github.com/BtbN/FFmpeg-Builds" in src
    assert lgpl == ("LICENSE.txt", "GNU LESSER GENERAL PUBLIC LICENSE\nVersion 3")
    assert gplv3 == ("COPYING.GPLv3", "GNU GENERAL PUBLIC LICENSE\nVersion 3")


def test_python_walks_runtime_requirements_only(tmp_path):
    find, _, _ = _fixture(tmp_path)
    entries = notices.python_entries(["alpha"], find)
    assert [(e.name, e.version, e.license) for e in entries] == [("alpha", "1.0", "MIT"),
                                                                 ("beta", "2.0", "BSD License")]
    assert entries[0].texts == [("LICENSE", "Alpha license text\nline two")]
    assert entries[1].texts == []


def test_npm_walks_production_dependencies(tmp_path):
    _, web, _ = _fixture(tmp_path)
    entries = notices.npm_entries(web)
    assert [(e.name, e.version, e.license) for e in entries] == [("@s/ypkg", "2.0.0", "ISC"), ("xpkg", "1.2.3", "MIT")]
    assert entries[0].texts == [("LICENSE.md", "Y license text")]


def test_fonts_and_render(tmp_path):
    find, web, fonts = _fixture(tmp_path)
    font = notices.font_entries(fonts)
    assert [(e.name, e.license) for e in font] == [("Foo", "OFL-1.1")]
    text = notices.render(notices.python_entries(["alpha"], find) + notices.npm_entries(web) + font)
    assert text.startswith("Gyrus third-party notices")
    for needle in ("alpha 1.0", "License: MIT", "Alpha license text", "xpkg 1.2.3", "Y license text",
                   "SIL Open Font License for Foo"):
        assert needle in text
    assert "zpkg" not in text and "gamma" not in text and "\r" not in text
    assert text == notices.render(notices.python_entries(["alpha"], find) + notices.npm_entries(web) + font)
