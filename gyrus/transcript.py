"""Read the conversation (questions and text answers) out of a Claude Code transcript JSONL.

The transcript format is internal to Claude Code and may change, so everything here is defensive:
unknown record types, odd shapes and malformed lines are skipped, never raised.
"""

import json
import os
import re
import threading
import zlib
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

BLOCK = 1 << 20  # the largest block the file is read backwards in (1 MiB)
START_BLOCK = 64 << 10  # the first block: a short tail is enough for most reads; each next block doubles
HISTORY_LIMIT = 200  # exchanges kept for Catch up's History and filter (the Conversation view keeps 50)
SUMMARY_CACHE_LIMIT = 64  # transcripts whose summary is remembered


@dataclass
class Exchange:
    question: str
    answer: str  # every text block of the turn, joined
    tools: int
    at: float
    last: str = ""  # the last non-empty text block of the turn ("" if Claude wrote none)


def _lines_at_reversed(path: Path, floor: int = 0):
    """Yield (offset, line) for the file's non-empty lines that start at or after byte `floor` (a line start),
    last first, without reading more than needed: small blocks first, doubling up to BLOCK."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        pos = f.tell()
        tail = b""
        block = min(START_BLOCK, BLOCK)
        while pos > floor:
            step = min(block, pos - floor)
            block = min(block * 2, BLOCK)
            pos -= step
            f.seek(pos)
            data = f.read(step) + tail
            end = pos + len(data)
            parts = data.split(b"\n")
            tail = parts[0]
            for line in reversed(parts[1:]):
                end -= len(line)
                if line.strip():
                    yield end, line
                end -= 1
        if tail.strip():
            yield floor, tail


def _lines_reversed(path: Path):
    """Yield the file's non-empty lines, last first, without reading more than needed."""
    for _, line in _lines_at_reversed(path):
        yield line


def _timestamp(rec: dict) -> float:
    ts = rec.get("timestamp")
    if isinstance(ts, str):
        try:
            return datetime.fromisoformat(ts).timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    return 0.0


_CMD_NAME = re.compile(r"<command-name>(.*?)</command-name>", re.S)
_CMD_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.S)


def _record_text(content) -> str | None:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        texts = [p.get("text") for p in content
                 if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str)]
        return "\n".join(texts).strip()
    return None


def _question_text(text: str) -> tuple[str, bool] | None:
    """(question, is_command) for a user record's text, or None when it isn't a question.

    A slash command or skill is recorded as <command-message>/<command-name>/<command-args> tags: it reads as
    "/name args". Whether it was a prompt (Claude replies) or purely local (/model, /clear) shows only in what
    follows it, so the caller decides; local output (<local-command-stdout>...) is never a question.
    """
    if not text or text.startswith("<local-command"):
        return None
    if text.startswith("<command-"):
        name = _CMD_NAME.search(text)
        if not name or not name.group(1).strip():
            return None
        args = _CMD_ARGS.search(text)
        args_text = args.group(1).strip() if args else ""
        return (f"{name.group(1).strip()} {args_text}".rstrip(), True)
    return (text, False)


def _classify(line: bytes):
    """Return ("q", text, at, is_command), ("a", text, tools, last_block), ("l",) for a local command's output,
    or None for a transcript line."""
    if b'"tool_result"' in line and b'"type":"text"' not in line and b'"type": "text"' not in line:
        return None  # a (possibly huge) tool output; not a question, so don't parse it
    try:
        rec = json.loads(line)
    except ValueError:
        return None
    if not isinstance(rec, dict) or rec.get("isSidechain") or rec.get("isMeta"):
        return None
    kind = rec.get("type")
    if kind == "system":  # /clear's output is a system record
        content = rec.get("content")
        return ("l",) if isinstance(content, str) and content.startswith("<local-command") else None
    msg = rec.get("message")
    if not isinstance(msg, dict):
        return None
    content = msg.get("content")
    if kind == "user":
        text = _record_text(content)
        if text is not None and text.startswith("<local-command"):
            return ("l",)
        q = _question_text(text) if text is not None else None
        return ("q", q[0], _timestamp(rec), q[1]) if q is not None else None
    if kind == "assistant" and isinstance(content, list):
        parts = [p for p in content if isinstance(p, dict)]
        blocks = [p["text"].strip() for p in parts
                  if p.get("type") == "text" and isinstance(p.get("text"), str) and p["text"].strip()]
        return ("a", "\n\n".join(blocks), sum(1 for p in parts if p.get("type") == "tool_use"),
                blocks[-1] if blocks else "")
    return None


def _scan(path: Path, floor: int = 0):
    """Yield (exchange, question line offset, question line, is_command) newest first, for the lines from byte
    `floor` on. Raises OSError / ValueError for an unreadable file.

    A slash command with no assistant turn after it was a local one (/model, /clear): it's dropped, unless it is
    the newest thing in the file with no local output after it (a skill whose reply hasn't started yet).
    """
    texts: list[str] = []  # answer texts after the current point, collected newest first
    tools, last = 0, ""
    replied = local = newer = False  # since the current point: an assistant turn / local output / a question
    for offset, line in _lines_at_reversed(Path(path), floor):
        item = _classify(line)
        if item is None:
            continue
        if item[0] == "l":
            local = True
            continue
        if item[0] == "a":
            replied = True
            if item[1]:
                texts.append(item[1])
            tools += item[2]
            last = last or item[3]  # read backwards: the first text block met is the turn's last
            continue
        if item[3] and not replied and (local or newer):
            local = False
            continue  # a local command: no exchange of its own
        yield Exchange(item[1], "\n\n".join(reversed(texts)), tools, item[2], last), offset, line, item[3]
        texts, tools, last = [], 0, ""
        replied = local = False
        newer = True


def _exchanges_newest_first(path: Path):
    """Yield the file's exchanges, newest first. Raises OSError / ValueError for an unreadable file."""
    for ex, _, _, _ in _scan(path):
        yield ex


def conversation(path: Path, limit: int = 50) -> list[Exchange]:
    """The last `limit` question/answer exchanges, oldest first. Missing or unreadable file -> []."""
    if limit <= 0:
        return []
    out: list[Exchange] = []
    try:
        for ex in _exchanges_newest_first(path):
            out.append(ex)
            if len(out) >= limit:
                break
    except (OSError, ValueError):
        return []
    out.reverse()
    return out


def history(path: Path) -> list[Exchange]:
    """The latest HISTORY_LIMIT exchanges, oldest first, for Catch up's History and filter."""
    return conversation(path, HISTORY_LIMIT)


@dataclass
class _Summary:
    """A transcript's summary, and where it can be extended from when the file only grew.

    `offset` is the start of the newest plain (non-command) question's line: that exchange is an exchange for
    good, and nothing before it can change, so only the lines from there on need reading again. `before` is
    the number of exchanges before it, exact when `exact`, else a lower bound (the capped scan stopped early)."""
    key: tuple[int, int]  # (mtime_ns, size) the result was read at
    result: dict | None
    offset: int | None = None
    line_len: int = 0
    line_crc: int = 0
    before: int = 0
    exact: bool = False


_summaries: "OrderedDict[str, _Summary]" = OrderedDict()
_summaries_lock = threading.Lock()


def _anchor(found: list[tuple[int, bytes, bool]], base: int, exact: bool) -> dict:
    """The _Summary fields for the newest plain question among `found` (newest first: offset, line, is_command);
    `base` is the number of exchanges before the first of them."""
    for j, (offset, line, is_command) in enumerate(found):
        if not is_command:
            return {"offset": offset, "line_len": len(line), "line_crc": zlib.crc32(line),
                    "before": base + len(found) - j - 1, "exact": exact}
    return {}


def _summary_full(path: Path, key: tuple[int, int]) -> _Summary:
    found: list[tuple[int, bytes, bool]] = []
    latest: dict | None = None
    for ex, offset, line, is_command in _scan(path):
        if latest is None:
            latest = {"question": ex.question, "answer": ex.last, "at": ex.at}
        found.append((offset, line, is_command))
        if len(found) >= HISTORY_LIMIT:
            break
    result = None if latest is None else {**latest, "count": len(found)}
    return _Summary(key, result, **_anchor(found, 0, len(found) < HISTORY_LIMIT))


def _line_unchanged(path: Path, old: _Summary) -> bool:
    try:
        with open(path, "rb") as f:
            f.seek(old.offset)
            return zlib.crc32(f.read(old.line_len)) == old.line_crc
    except OSError:
        return False


def _summary_extend(path: Path, old: _Summary, key: tuple[int, int]) -> _Summary | None:
    """The summary of a file that has only had lines appended since `old`, from its anchor on; None when
    that can't be told (rewritten or shrunk file, too many exchanges since, a bound that no longer holds)."""
    if old.offset is None or key[1] < old.key[1] or not _line_unchanged(path, old):
        return None
    found: list[tuple[int, bytes, bool]] = []
    latest: dict | None = None
    for ex, offset, line, is_command in _scan(path, old.offset):
        if latest is None:
            latest = {"question": ex.question, "answer": ex.last, "at": ex.at}
        found.append((offset, line, is_command))
        if len(found) >= HISTORY_LIMIT:
            return None
    total = old.before + len(found)
    if latest is None or (not old.exact and total < HISTORY_LIMIT):
        return None
    return _Summary(key, {**latest, "count": min(total, HISTORY_LIMIT)}, **_anchor(found, old.before, old.exact))


def summary(path: Path) -> dict | None:
    """{question, answer, at, count} for the latest exchange, or None for a missing, unreadable or
    question-less file. answer is that exchange's last text block ("" before Claude writes any); count is
    the number of exchanges, capped at HISTORY_LIMIT. Reads back from the end only as far as that cap, and
    remembers the result per file (by mtime and size): a file that only grew is read again from its newest
    question on, not back to the cap."""
    k = str(path)
    try:
        st = os.stat(path)
        key = (st.st_mtime_ns, st.st_size)
        with _summaries_lock:
            old = _summaries.get(k)
            if old is not None:
                _summaries.move_to_end(k)
        if old is not None and old.key == key:
            return None if old.result is None else dict(old.result)
        new = _summary_extend(Path(path), old, key) if old is not None else None
        if new is None:
            new = _summary_full(Path(path), key)
    except (OSError, ValueError):
        with _summaries_lock:
            _summaries.pop(k, None)
        return None
    with _summaries_lock:
        _summaries[k] = new
        _summaries.move_to_end(k)
        while len(_summaries) > SUMMARY_CACHE_LIMIT:
            _summaries.popitem(last=False)
    return None if new.result is None else dict(new.result)
