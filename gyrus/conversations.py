"""Find Claude Code conversations on disk: a folder's past ones, and recent ones running outside Gyrus.

Transcripts live at <root>/<folder slug>/<claude id>.jsonl (subagent transcripts nest deeper and are ignored).
Reading goes through gyrus.transcript; results are cached per file by (mtime_ns, size).
"""

import json
import os
import re
import threading
from collections import OrderedDict
from pathlib import Path

from gyrus import transcript

OUTSIDE_SECONDS = 900  # a transcript touched this recently, and not ours, is probably running elsewhere
_CWD_SCAN_LINES = 100  # the cwd shows up in the first records; don't read a whole transcript for it

# Each file takes up to three entries (cwd, history, summary) and a folder listing touches them all, so the cap must
# stay above a few folders' worth of conversations or every listing would re-read them.
CACHE_LIMIT = 256
_cache: "OrderedDict[tuple[str, str], tuple[tuple[int, int], object]]" = OrderedDict()  # least recently used first
_cache_lock = threading.Lock()  # listings run on worker threads


def folder_slug(cwd: str) -> str:
    """Claude's directory name for a folder: every non-alphanumeric character becomes '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


def _cached(path: Path, kind: str, st: os.stat_result, load):
    key, k = (st.st_mtime_ns, st.st_size), (str(path), kind)
    with _cache_lock:
        hit = _cache.get(k)
        if hit is not None and hit[0] == key:
            _cache.move_to_end(k)
            return hit[1]
    value = load(path)
    with _cache_lock:
        _cache[k] = (key, value)
        _cache.move_to_end(k)
        while len(_cache) > CACHE_LIMIT:
            _cache.popitem(last=False)
    return value


def _evict_missing(folder: Path, present: list[Path]) -> None:
    """Drop cached entries of files in folder that the listing no longer finds (deleted or renamed)."""
    here = {str(p) for p in present}
    with _cache_lock:
        for k in [k for k in _cache if k[0] not in here and os.path.dirname(k[0]) == str(folder)]:
            del _cache[k]


def _read_cwd(path: Path) -> str | None:
    try:
        with open(path, "rb") as f:
            for i, line in enumerate(f):
                if i >= _CWD_SCAN_LINES:
                    break
                if b'"cwd"' not in line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                cwd = rec.get("cwd") if isinstance(rec, dict) else None
                if isinstance(cwd, str) and cwd:
                    return cwd
    except OSError:
        pass
    return None


def transcript_cwd(path: Path) -> str | None:
    """The `cwd` of the first record that has one, or None."""
    return _read_cwd(Path(path))


def _top_level(folder: Path):
    """(path, stat) for each *.jsonl directly inside `folder`; [] if it can't be listed."""
    out = []
    try:
        with os.scandir(folder) as it:
            for e in it:
                if e.name.endswith(".jsonl"):
                    try:
                        if e.is_file():
                            out.append((Path(e.path), e.stat()))
                    except OSError:
                        continue
    except OSError:
        return []
    return out


def _project_dirs(root: Path):
    try:
        with os.scandir(root) as it:
            return [Path(e.path) for e in it if e.is_dir()]
    except OSError:
        return []


def find_transcript(root: Path, cid: str) -> Path | None:
    """root/*/<cid>.jsonl, or None."""
    if not cid or any(c in cid for c in "/\\"):
        return None
    for d in _project_dirs(Path(root)):
        p = d / f"{cid}.jsonl"
        if p.is_file():
            return p
    return None


def list_conversations(root: Path, cwd: str) -> list[dict]:
    """The folder's conversations, newest first. Rows without a question are skipped."""
    want = os.path.normcase(cwd)
    rows = []
    folder = Path(root) / folder_slug(cwd)
    files = _top_level(folder)
    _evict_missing(folder, [p for p, _ in files])
    for path, st in files:
        got = _cached(path, "cwd", st, _read_cwd)
        if not isinstance(got, str) or os.path.normcase(got) != want:
            continue
        hist = _cached(path, "history", st, transcript.history)
        if not hist:
            continue
        questions = [ex.question for ex in hist]
        rows.append({"id": path.stem, "first": questions[0], "last": questions[-1], "at": hist[-1].at,
                     "count": len(hist), "questions": questions, "mtime": st.st_mtime})
    rows.sort(key=lambda r: r["mtime"], reverse=True)
    return rows


def outside(root: Path, now: float, exclude: set[str], window: float = OUTSIDE_SECONDS) -> list[dict]:
    """Conversations modified within `window` seconds of `now`, other than `exclude`, newest first."""
    found = []
    for d in _project_dirs(Path(root)):
        files = _top_level(d)
        _evict_missing(d, [p for p, _ in files])
        for path, st in files:
            if path.stem in exclude or now - st.st_mtime > window:
                continue
            s = _cached(path, "summary", st, transcript.summary)
            if not isinstance(s, dict):
                continue
            cwd = _cached(path, "cwd", st, _read_cwd)
            found.append((st.st_mtime, {"id": path.stem, "cwd": cwd or "", "at": s["at"],
                                        "question": s["question"], "answer": s["answer"]}))
    found.sort(key=lambda t: t[0], reverse=True)
    return [row for _, row in found]
