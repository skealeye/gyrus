"""Read Claude Code's agent files: subagent transcripts and meta, background launches and ends in a session.

Like transcript.py this reads an internal format, so everything is defensive: odd shapes and
malformed lines are skipped, never raised.
"""

import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from .transcript import _lines_reversed

PENDING_CAP = 200
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_NOTE_ID = re.compile(r"<task-notification>.*?<task-id>(.*?)</task-id>", re.S)
_BG_ID = re.compile(r"with ID:\s*(\S+?)\.?\s")
_OUT_FILE = re.compile(r"(?:Output is being written to:|output_file:)\s*(.+?\.output)")
_STOP_TOOLS = ("TaskStop", "KillShell", "KillBash")
GHOST_SECONDS = 5.0  # a hook row whose agent has written no files by then is an internal agent: not listed


def _first_line(text) -> str:
    return str(text).strip().split("\n", 1)[0].strip() if text else ""


def _base(path) -> str:
    return str(path).replace(chr(92), "/").rstrip("/").rsplit("/", 1)[-1]


def phrase(tool_name: str, tool_input: dict) -> str:
    """A short 'doing now' phrase for one tool call (spec §5)."""
    inp = tool_input if isinstance(tool_input, dict) else {}
    name = tool_name or ""
    try:
        if name == "Read" and inp.get("file_path"):
            return f"Reading {_base(inp['file_path'])}"
        if name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            path = inp.get("file_path") or inp.get("notebook_path")
            if path:
                return f"Editing {_base(path)}"
        if name in ("Bash", "PowerShell") and inp.get("command"):
            return f"Running {_first_line(inp['command'])}"
        if name in ("Grep", "Glob") and inp.get("pattern"):
            return f"Searching for {inp['pattern']}"
        if name == "WebSearch" and inp.get("query"):
            return f"Searching the web for {inp['query']}"
        if name == "WebFetch" and inp.get("url"):
            host = urlparse(str(inp["url"])).hostname
            if host:
                return f"Reading {host}"
        if name in ("Agent", "Task") and inp.get("description"):
            return f"Starting an agent: {inp['description']}"
    except (TypeError, ValueError):
        pass
    return name or "Working…"


def read_meta(path: Path) -> dict | None:
    """{type, description, finished} from an agent-<id>.meta.json; None if missing or unreadable."""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    return {
        "type": str(d.get("agentType") or ""),
        "description": str(d.get("description") or ""),
        "finished": d.get("finished") is True or d.get("stoppedByUser") is True,
    }


def _blocks(rec: dict) -> list:
    msg = rec.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def latest_step(path: Path) -> str:
    """Phrase of the last tool_use of the last assistant message, tail-read."""
    bad = False
    try:
        for line in _lines_reversed(Path(path)):
            if b'"assistant"' not in line:  # skip a big tool result without parsing it
                s = line.strip()
                if not (s.startswith(b"{") and s.endswith(b"}")):
                    bad = True
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                bad = True
                continue
            if not isinstance(rec, dict) or rec.get("type") != "assistant":
                continue
            uses = [b for b in _blocks(rec) if b.get("type") == "tool_use"]
            if uses:
                return phrase(str(uses[-1].get("name") or ""), uses[-1].get("input"))
            return "Thinking…"
    except OSError:
        return "Working…"
    return "Working…" if bad else "Thinking…"


def _timestamp(rec: dict) -> float:
    ts = rec.get("timestamp")
    if isinstance(ts, str):
        try:
            return datetime.fromisoformat(ts).timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    return 0.0


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            b["text"] for b in content if isinstance(b, dict) and isinstance(b.get("text"), str)
        )
    return ""


def _launch(rec: dict, uses: dict) -> dict | None:
    tur = rec.get("toolUseResult")
    if not isinstance(tur, dict):
        return None
    at = _timestamp(rec)
    results = [b for b in _blocks(rec) if b.get("type") == "tool_result"]
    text = _text_of(results[0].get("content")) if results else ""
    use = uses.get(results[0].get("tool_use_id")) if results else None
    use = use or {}
    if isinstance(use, tuple):
        use = {"name": use[0], "input": use[1]}
    inp = use.get("input") if isinstance(use.get("input"), dict) else {}
    m = _OUT_FILE.search(text)
    if tur.get("isAsync") and tur.get("status") == "async_launched" and tur.get("agentId"):
        return {"id": str(tur["agentId"]), "kind": "agent", "task": str(tur.get("description") or ""),
                "output": None, "at": at}
    if use.get("name") == "Workflow":
        tid = tur.get("taskId") or tur.get("workflowId") or tur.get("backgroundTaskId")
        if not tid:
            b = _BG_ID.search(text + " ")
            tid = b.group(1) if b else None
        if tid:
            out = tur.get("outputFile") or (m.group(1) if m else None)
            task = inp.get("description") or inp.get("name") or _first_line(inp.get("script"))
            return {"id": str(tid), "kind": "workflow", "task": str(task or ""), "output": out, "at": at}
        return None
    if tur.get("backgroundTaskId"):
        task = inp.get("description") or _first_line(inp.get("command"))
        return {"id": str(tur["backgroundTaskId"]), "kind": "command", "task": str(task or ""),
                "output": m.group(1) if m else None, "at": at}
    return None


def _notice_text(rec: dict) -> str:
    """Text that may hold a <task-notification>: a user message, or, while Claude is busy, the queued copies
    (an `attachment` of type queued_command and a `queue-operation` enqueue), which are often the only ones."""
    kind = rec.get("type")
    if kind == "user":
        msg = rec.get("message")
        return _text_of(msg.get("content")) if isinstance(msg, dict) else ""
    if kind == "attachment":
        att = rec.get("attachment")
        prompt = att.get("prompt") if isinstance(att, dict) else None
        return prompt if isinstance(prompt, str) else ""
    if kind == "queue-operation" and rec.get("operation") == "enqueue":
        content = rec.get("content")
        return content if isinstance(content, str) else ""
    return ""


def _stopped(rec: dict, use) -> str | None:
    """The task a TaskStop (or KillShell) result ended; it sends no notification of its own."""
    if isinstance(use, tuple) and use[0] in _STOP_TOOLS:
        inp = use[1] if isinstance(use[1], dict) else {}
        tid = inp.get("task_id") or inp.get("shell_id")
        if tid:
            return str(tid)  # a failed stop ("is not running") means it had already ended too
    tur = rec.get("toolUseResult")
    if isinstance(tur, dict) and tur.get("task_id") and "stopped task" in str(tur.get("message") or ""):
        return str(tur["task_id"])
    return None


def scan_session(path: Path, offset: int, pending: dict | None = None) -> tuple[list[dict], list[str], int]:
    """Launches and ended task ids in the session transcript from byte `offset`; whole lines only.

    `pending` is a caller-owned map of tool_use_id -> (name, input) that carries tool_use blocks
    between calls, so a result in a later poll still pairs with its tool_use. Paired entries are
    dropped and the map is capped to the newest PENDING_CAP.
    """
    uses = pending if pending is not None else {}
    try:
        with open(path, "rb") as f:
            if offset > os.fstat(f.fileno()).st_size:
                offset = 0  # the file was replaced or shrunk
            f.seek(offset)
            data = f.read()
    except OSError:
        return [], [], offset
    cut = data.rfind(b"\n")
    if cut < 0:
        return [], [], offset
    launches: list[dict] = []
    ended: list[str] = []
    for raw in data[: cut + 1].split(b"\n"):
        if not raw.strip():
            continue
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        for b in _blocks(rec):
            if b.get("type") == "tool_use" and b.get("id"):
                uses[b["id"]] = (str(b.get("name") or ""), b.get("input") if isinstance(b.get("input"), dict) else {})
        text = _notice_text(rec)
        if "<task-notification>" in text:
            ended += _NOTE_ID.findall(text)
            continue
        if rec.get("type") != "user":
            continue
        launch = _launch(rec, uses)
        if launch:
            launches.append(launch)
        for b in _blocks(rec):
            if b.get("type") == "tool_result":
                tid = _stopped(rec, uses.pop(b.get("tool_use_id"), None))
                if tid:
                    ended.append(tid)
    while len(uses) > PENDING_CAP:
        del uses[next(iter(uses))]
    return launches, list(dict.fromkeys(ended)), offset + cut + 1


def last_output_line(path: Path) -> str:
    """Last non-empty line of a command's output file, ANSI stripped; '' if none."""
    try:
        for line in _lines_reversed(Path(path)):
            text = _ANSI.sub("", line.decode("utf-8", "replace"))
            for seg in reversed(text.split("\r")):  # progress output rewrites the line with \r
                if seg.strip():
                    return seg.strip()
    except OSError:
        pass
    return ""


def subagents_dir(transcript_path: Path) -> Path:
    return Path(transcript_path).with_suffix("") / "subagents"


def agent_files(transcript_path: Path, agent_id: str) -> tuple[Path, Path]:
    """The agent's transcript and meta file next to the session transcript."""
    sub = subagents_dir(transcript_path)
    return sub / f"agent-{agent_id}.jsonl", sub / f"agent-{agent_id}.meta.json"


def meta_ids(transcript_path: Path) -> list[str]:
    """Agent ids with a meta file in the session's subagents folder (a directory listing, no reads)."""
    try:
        names = os.listdir(subagents_dir(transcript_path))
    except OSError:
        return []
    return [n[6:-10] for n in names if n.startswith("agent-") and n.endswith(".meta.json") and len(n) > 16]


def _size(path) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _sig(path) -> tuple[int, int] | None:
    """(mtime_ns, size) of a file, None if it can't be stat'ed: what a cached read of it is keyed by."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


DONE_CAP = 2000
OUTSIDE_AGENT_SECONDS = 120  # an unfinished agent written this recently, in a conversation brought in, is still running


def _running_since(session: Path, aid: str, since: float) -> bool:
    """True when the agent's meta isn't finished and its files were written at or after `since`."""
    apath, meta_path = agent_files(session, aid)
    meta = read_meta(meta_path)
    if meta is None or meta["finished"]:
        return False
    try:
        return max(os.path.getmtime(p) for p in (apath, meta_path) if os.path.exists(p)) >= since
    except (OSError, ValueError):
        return False


class _Watch:
    """One watched session transcript: where the next scan starts, its pending tool_use map, and the agents
    already in its subagents folder when the watch (re)started, which belong to a process that is gone."""

    def __init__(self, path: str, offset: int, live_since: float | None = None):
        """live_since: a conversation brought in from outside Gyrus. Its agents may still be running in the old
        process, so those not finished and written since this time are left unseen, to be listed."""
        self.path = path
        self.offset = offset
        self.pending: dict = {}
        self.seen: set[str] = set(meta_ids(Path(path)))
        if live_since is not None:
            self.seen = {aid for aid in self.seen if not _running_since(Path(path), aid, live_since)}

    def rebase(self) -> None:
        """Skip everything written so far: after a restart those launches and agents died with the process."""
        self.offset = _size(self.path)
        self.pending.clear()
        self.seen |= set(meta_ids(Path(self.path)))


@dataclass
class _Priv:
    """What a row needs beyond its public fields."""
    src: str | None = None  # session transcript the row's launch (or merged launch) came from
    apath: Path | None = None  # agent transcript
    meta: Path | None = None  # agent meta file
    out: Path | None = None  # command / workflow output file
    desc: bool = False  # task came from a real description
    hook: bool = False  # made by a SubagentStart hook and no agent files seen yet
    # Reads cached by the file's (mtime_ns, size), so an unchanged file costs one stat per poll, not a read.
    meta_sig: tuple[int, int] | None = None
    meta_val: dict | None = None
    now_sig: tuple[int, int] | None = None
    now_val: str = ""


class _Tile:
    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.priv: dict[str, _Priv] = {}
        self.watches: dict[str, _Watch] = {}
        self.current: str | None = None
        self.done: dict[str, None] = {}  # ids that already ended, so a late launch scan can't revive them

    def drop(self, rid: str) -> bool:
        self.done[rid] = None  # an end seen before its launch still counts
        while len(self.done) > DONE_CAP:
            del self.done[next(iter(self.done))]
        return self.remove(rid)

    def remove(self, rid: str) -> bool:
        """Unlist without marking it ended (a later launch or meta file may list it again)."""
        if rid not in self.rows:
            return False
        del self.rows[rid]
        del self.priv[rid]
        return True

    def snapshot(self) -> list:
        return [(r["id"], r["task"], r["type"], r["now"]) for r in self.rows.values()]


class AgentTracker:
    """Live agent / background command / workflow rows per Gyrus tile (spec §4-§6).

    Rows are keyed by id (an agent's hook id and its transcript launch are one row) and belong to
    the tile, not Claude's session id, so they survive /clear and /resume.
    """

    def __init__(self, clock: Callable[[], float] = time.time):
        self._clock = clock
        self._tiles: dict[str, _Tile] = {}

    # -- reading ---------------------------------------------------------------------------

    def rows(self, sid: str) -> list[dict]:
        tile = self._tiles.get(sid)
        return [dict(r) for r in tile.rows.values()] if tile else []

    def has_rows(self) -> bool:
        return any(t.rows for t in self._tiles.values())

    def clear(self, sid: str) -> bool:
        """The tile's Claude exited or restarted: drop its rows and skip what the old process wrote."""
        tile = self._tiles.get(sid)
        if not tile:
            return False
        had = bool(tile.rows)
        tile.rows.clear()
        tile.priv.clear()
        self._prune(tile)
        for w in tile.watches.values():
            w.rebase()
        return had

    def forget(self, sid: str) -> None:
        """Drop the tile entirely (rows, watched transcripts, ended ids)."""
        self._tiles.pop(sid, None)

    # -- feeding ---------------------------------------------------------------------------

    def watch_transcript(self, sid: str, path: Path, outside: bool = False) -> None:
        """Start (or switch to) the tile's session transcript. Scanning starts at its current end:
        launches already in a resumed transcript belong to processes that are gone, except when the conversation
        was brought in from outside Gyrus (`outside`): its recently active agents may still be running, so list them."""
        tile = self._tiles.setdefault(sid, _Tile())
        key = str(path)
        if tile.current == key:
            return
        old = tile.watches.get(tile.current) if tile.current else None
        if old:
            self._scan(tile, old)  # catch a launch written just before the switch
        if key not in tile.watches:
            tile.watches[key] = _Watch(key, _size(path), self._clock() - OUTSIDE_AGENT_SECONDS if outside else None)
        tile.current = key
        if outside:
            self._discover(tile, tile.watches[key])  # now, not at the next poll: an idle tile isn't polled for agents
        self._prune(tile)

    def on_hook(self, sid: str, data: dict) -> bool:
        if not isinstance(data, dict):
            return False
        name = data.get("hook_event_name")
        aid = data.get("agent_id")
        if name not in ("SubagentStart", "SubagentStop") or not aid:
            return False
        aid = str(aid)
        tile = self._tiles.setdefault(sid, _Tile())
        if name == "SubagentStop":
            return tile.drop(aid)
        if aid in tile.rows or aid in tile.done:
            return False
        atp, tp = data.get("agent_transcript_path"), data.get("transcript_path")
        if atp:
            priv = _Priv(apath=Path(atp), meta=Path(atp).with_suffix(".meta.json"))
        elif tp:
            apath, meta_path = agent_files(Path(tp), aid)
            priv = _Priv(apath=apath, meta=meta_path)
        else:
            priv = _Priv()
        priv.hook = True
        label = str(data.get("agent_type") or "") or "agent"
        self._add(tile, aid, "agent", label, label, priv)
        return True

    # -- polling ---------------------------------------------------------------------------

    def poll(self, working: set[str]) -> set[str]:
        changed: set[str] = set()
        for sid, tile in list(self._tiles.items()):
            try:
                before = tile.snapshot()
                self._poll_tile(sid in working, tile)
                if tile.snapshot() != before:
                    changed.add(sid)
            except Exception:  # never let a bad file break the tick
                continue
        return changed

    def _scan(self, tile: _Tile, w: _Watch) -> None:
        try:
            launches, ended, w.offset = scan_session(Path(w.path), w.offset, w.pending)
        except Exception:
            return
        for ln in launches:
            self._launch(tile, w.path, ln)
        for tid in ended:
            tile.drop(tid)

    def _discover(self, tile: _Tile, w: _Watch) -> None:
        """List agents from the session's subagents folder: SubagentStart can't be relied on to fire."""
        for aid in meta_ids(Path(w.path)):
            if aid in w.seen or aid in tile.rows or aid in tile.done:
                continue
            apath, meta_path = agent_files(Path(w.path), aid)
            meta = read_meta(meta_path)
            if meta is None:
                continue  # half-written: next time
            w.seen.add(aid)
            if not meta["finished"]:
                self._add(tile, aid, "agent", "agent", "agent", _Priv(src=w.path, apath=apath, meta=meta_path))

    def _poll_tile(self, working: bool, tile: _Tile) -> None:
        # A transcript is scanned while Working, and on every poll while it has open rows (their end notice can
        # land when the session is idle); older transcripts are only kept while they have open rows.
        for key, w in list(tile.watches.items()):
            if key != tile.current or working or self._open_rows(tile, key):
                self._scan(tile, w)
        cur = tile.watches.get(tile.current) if tile.current else None
        if cur is not None and (working or any(r["kind"] == "agent" for r in tile.rows.values())):
            try:
                self._discover(tile, cur)
            except Exception:
                pass
        now = self._clock()
        for rid in list(tile.rows):
            p, row = tile.priv[rid], tile.rows[rid]
            if p.hook:
                if (p.apath is not None and p.apath.exists()) or (p.meta is not None and p.meta.exists()):
                    p.hook = False
                elif now - row["started"] >= GHOST_SECONDS:
                    tile.remove(rid)  # no ghost "Thinking…" row for an internal agent
                    continue
            if p.meta is not None:
                try:
                    meta = self._meta(p)
                except Exception:
                    meta = None
                if meta and meta["finished"]:
                    tile.drop(rid)
                    continue
                self._apply_meta(row, p, meta)
            try:
                row["now"] = self._now(row, p)
            except Exception:
                pass
        self._prune(tile)

    @staticmethod
    def _meta(p: _Priv) -> dict | None:
        sig = _sig(p.meta)  # taken before the read: a write in between shows as a changed sig next time
        if sig is not None and sig == p.meta_sig:
            return p.meta_val
        meta = read_meta(p.meta)
        p.meta_sig, p.meta_val = sig, meta
        return meta

    @staticmethod
    def _apply_meta(row: dict, p: _Priv, meta: dict | None) -> None:
        if not meta:
            return
        if meta["description"]:
            row["task"], p.desc = meta["description"], True
        if meta["type"]:
            row["type"] = meta["type"]

    @staticmethod
    def _open_rows(tile: _Tile, key: str) -> bool:
        return any(p.src == key for p in tile.priv.values())

    def _prune(self, tile: _Tile) -> None:
        tile.watches = {k: w for k, w in tile.watches.items() if k == tile.current or self._open_rows(tile, k)}

    def _launch(self, tile: _Tile, src: str, ln: dict) -> None:
        rid, kind, task = ln["id"], ln["kind"], ln["task"]
        if rid in tile.done:
            return
        if rid in tile.rows:  # the hook got there first: it knows the type, the transcript knows the task
            p = tile.priv[rid]
            if task and not p.desc:
                tile.rows[rid]["task"], p.desc = task, True
            p.hook = False  # the transcript launched it: a real agent
            if p.src is None:
                p.src = src  # its end notice will land in this transcript
            return
        if kind == "agent":
            apath, meta_path = agent_files(Path(src), rid)
            self._add(tile, rid, "agent", "agent", task or "agent", _Priv(src=src, apath=apath, meta=meta_path, desc=bool(task)))
        else:
            label = "workflow" if kind == "workflow" else "background command"
            out = Path(ln["output"]) if ln.get("output") else None
            self._add(tile, rid, kind, label, task or label, _Priv(src=src, out=out))

    def _add(self, tile: _Tile, rid: str, kind: str, type_: str, task: str, p: _Priv) -> None:
        row = {"id": rid, "kind": kind, "task": task, "type": type_, "started": self._clock(), "now": ""}
        if p.meta is not None:
            try:
                self._apply_meta(row, p, read_meta(p.meta))
            except Exception:
                pass
        tile.rows[rid] = row
        tile.priv[rid] = p
        try:
            row["now"] = self._now(row, p)
        except Exception:
            row["now"] = "Working…"

    @staticmethod
    def _now(row: dict, p: _Priv) -> str:
        if row["kind"] == "agent":
            sig = _sig(p.apath) if p.apath is not None else None
            if sig is None:
                return row["now"] or "Thinking…"
            if sig != p.now_sig:
                p.now_val = latest_step(p.apath)
                p.now_sig = sig if p.now_val != "Working…" else None  # a failed read is retried next poll
            return p.now_val
        if not p.out:
            return "Working…"
        sig = _sig(p.out)
        if sig is None or sig != p.now_sig:
            p.now_val = last_output_line(p.out) or "Working…"
            p.now_sig = sig
        return p.now_val
