"""Reads color schemes from Windows Terminal (built-ins plus settings.json) for Settings > Colors > Import."""

import json
import os
import re
from pathlib import Path

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_REQUIRED = ["background", "foreground", "black", "red", "green", "yellow", "blue", "purple", "cyan", "white",
             "brightBlack", "brightRed", "brightGreen", "brightYellow", "brightBlue", "brightPurple", "brightCyan", "brightWhite"]
_OPTIONAL = ["cursorColor", "selectionBackground"]


def find_settings_files(local_appdata) -> list[Path]:
    """Windows Terminal's settings.json files that exist under %LOCALAPPDATA%: packaged (stable, then Preview), then unpackaged."""
    if not local_appdata:
        return []
    base = Path(local_appdata)
    found: list[Path] = []
    try:
        for pattern in ("Microsoft.WindowsTerminal_*", "Microsoft.WindowsTerminalPreview_*"):
            for pkg in sorted((base / "Packages").glob(pattern)):
                found.append(pkg / "LocalState" / "settings.json")
        found.append(base / "Microsoft" / "Windows Terminal" / "settings.json")
        return [p for p in found if p.is_file()]
    except OSError:
        return []


def default_paths() -> list[Path]:
    return find_settings_files(os.environ.get("LOCALAPPDATA"))


def _strip_jsonc(text: str) -> str:
    """Removes // and /* */ comments and trailing commas, leaving string contents alone."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            while i < n and text[i] not in "\r\n":
                i += 1
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
        else:
            out.append(c)
            i += 1
    cleaned = "".join(out)
    # a comma followed only by whitespace and a closing bracket (strings were kept, so rescan outside them)
    result: list[str] = []
    i, n = 0, len(cleaned)
    while i < n:
        c = cleaned[i]
        if c == '"':
            j = i + 1
            while j < n and cleaned[j] != '"':
                j += 2 if cleaned[j] == "\\" else 1
            result.append(cleaned[i:j + 1])
            i = j + 1
        elif c == ",":
            j = i + 1
            while j < n and cleaned[j] in " \t\r\n":
                j += 1
            if j < n and cleaned[j] in "]}":
                i += 1
            else:
                result.append(c)
                i += 1
        else:
            result.append(c)
            i += 1
    return "".join(result)


def _clean(entry) -> dict | None:
    if not isinstance(entry, dict):
        return None
    name = entry.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    out = {"name": name}
    for k in _REQUIRED:
        v = entry.get(k)
        if not isinstance(v, str) or not _HEX.match(v):
            return None
        out[k] = v
    for k in _OPTIONAL:
        v = entry.get(k)
        if isinstance(v, str) and _HEX.match(v):
            out[k] = v
    return out


def read_schemes(paths) -> list[dict]:
    """The valid schemes in those files, deduped by name (the first wins). Any problem gives fewer schemes, never an error."""
    schemes: list[dict] = []
    seen: set[str] = set()
    for path in paths:
        try:
            data = json.loads(_strip_jsonc(Path(path).read_text(encoding="utf-8-sig")))
            entries = data.get("schemes") if isinstance(data, dict) else None
            if not isinstance(entries, list):
                continue
            for e in entries:
                s = _clean(e)
                if s and s["name"] not in seen:
                    seen.add(s["name"])
                    schemes.append(s)
        except (OSError, ValueError):
            continue
    return schemes


def all_schemes(paths) -> list[dict]:
    """Windows Terminal's built-in schemes with the user's settings.json schemes merged over them by name (the user
    wins): built-ins keep their order, a same-named user scheme takes its place, user-only schemes follow."""
    from gyrus.wt_builtin import BUILTIN_SCHEMES
    user = read_schemes(paths)
    by_name = {s["name"]: s for s in user}
    out = [by_name.get(b["name"], dict(b)) for b in BUILTIN_SCHEMES]
    builtin_names = {b["name"] for b in BUILTIN_SCHEMES}
    return out + [s for s in user if s["name"] not in builtin_names]
