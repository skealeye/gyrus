"""Plan 7 hub persistence: resume spawns, the restore file writer and conversation queries."""

import asyncio
import json
import os
import time
from pathlib import Path

from websockets.asyncio.client import connect

from gyrus.conversations import OUTSIDE_SECONDS, folder_slug
from gyrus.server.hub import Hub
from gyrus.sessions import RanLog, SessionStore
from tests.server.test_hub import SILENT, TOKEN, Spawns, status_rec, wait_status, wait_t, write_spool


def write_transcript(root: Path, cid: str, cwd: str, questions: list[str], mtime: float | None = None) -> Path:
    d = root / folder_slug(cwd)
    d.mkdir(parents=True, exist_ok=True)
    recs = []
    for i, q in enumerate(questions):
        recs.append({"type": "user", "cwd": cwd, "timestamp": f"2026-01-01T10:0{i}:00.000Z",
                     "message": {"role": "user", "content": q}})
        recs.append({"type": "assistant", "timestamp": f"2026-01-01T10:0{i}:05.000Z",
                     "message": {"role": "assistant", "content": [{"type": "text", "text": f"re {q}"}]}})
    p = d / f"{cid}.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in recs) + "\n", encoding="utf-8")
    if mtime is not None:
        os.utime(p, (mtime, mtime))
    return p


class Env:
    def __init__(self, tmp_path: Path):
        self.tmp = tmp_path
        self.spool = tmp_path / "spool.jsonl"
        self.root = tmp_path / "claude-projects"
        self.root.mkdir()
        self.work = tmp_path / "work"
        self.work.mkdir()
        self.cwd = str(self.work)
        self.store = SessionStore(tmp_path / "sessions.json")
        self.ran = RanLog(tmp_path / "ran.json")
        self.spawns = Spawns()

    async def start(self):
        self.hub = Hub(self.spawns, TOKEN, spool=self.spool, sessions=self.store, ran=self.ran, claude_root=self.root)
        port = await self.hub.serve()
        return f"ws://127.0.0.1:{port}/?token={TOKEN}"


async def spawn_msg(ws, cwd, req="r1", **extra):
    await ws.send(json.dumps({"t": "spawn", "cwd": cwd, "cols": 100, "rows": 30, "req": req, **extra}))
    for _ in range(100):
        msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
        if msg["t"] in ("spawned", "spawn_failed") and msg.get("req") == req:
            return msg
    raise AssertionError("no spawn reply")


async def wait_req(ws, t, req, limit=400):
    for _ in range(limit):
        msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
        if msg["t"] == t and msg.get("req") == req:
            return msg
    raise AssertionError(f"{t} {req} not seen")


async def wait_file(path: Path, pred=lambda data: True, seconds=3.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                data = None
            if data is not None and pred(data):
                return data
        await asyncio.sleep(0.05)
    raise AssertionError(f"{path.name} not written as expected")


def snap(sessions, enabled=True):
    return json.dumps({"t": "snapshot", "enabled": enabled, "sessions": sessions})


async def test_resume_spawn_uses_given_id(tmp_path):
    env = Env(tmp_path)
    write_transcript(env.root, "id-a", env.cwd, ["qa"])
    write_transcript(env.root, "id-b", env.cwd, ["qb"])
    url = await env.start()
    try:
        async with connect(url) as ws:
            a = await spawn_msg(ws, env.cwd, "a", resume="id-a", model="claude-haiku-5-5", effort="high", verbose=True)
            b = await spawn_msg(ws, env.cwd, "b", resume="id-b")
            assert a["t"] == b["t"] == "spawned"
            assert env.spawns.calls[0] == {"resume": "id-a", "model": "claude-haiku-5-5", "effort": "high", "verbose": True}
            assert env.spawns.calls[1] == {"resume": "id-b"}
            assert env.hub._claude_ids[a["sid"]] == "id-a" and env.hub._claude_ids[b["sid"]] == "id-b"
            for _ in range(60):
                if {"id-a", "id-b"} <= env.ran.ids():
                    break
                await asyncio.sleep(0.05)
            assert {"id-a", "id-b"} <= env.ran.ids()
    finally:
        await env.hub.close()


async def test_spawn_failed_reasons(tmp_path):
    env = Env(tmp_path)
    url = await env.start()
    try:
        async with connect(url) as ws:
            msg = await spawn_msg(ws, str(tmp_path / "gone"), "f")
            assert msg["t"] == "spawn_failed" and msg["reason"] == "folder" and msg["message"]
            msg = await spawn_msg(ws, env.cwd, "c", resume="no-such-id")
            assert msg["t"] == "spawn_failed" and msg["reason"] == "conversation" and msg["message"]
            assert env.spawns.calls == []
    finally:
        await env.hub.close()


async def test_no_write_before_enabled(tmp_path):
    env = Env(tmp_path)
    url = await env.start()
    try:
        async with connect(url) as ws:
            sid = (await spawn_msg(ws, env.cwd))["sid"]
            write_spool(env.spool, sid, hook_event_name="SessionStart", session_id="cid-1")
            await wait_t(ws, "ids")
            await ws.send(snap([{"sid": sid, "name": "x", "slot": 0, "minimized": False, "pinned": False}], enabled=False))
            await asyncio.sleep(0.8)
            assert not env.store.path.exists()
    finally:
        await env.hub.close()
    assert not env.store.path.exists()


async def test_snapshot_merges_and_saves(tmp_path):
    env = Env(tmp_path)
    url = await env.start()
    try:
        async with connect(url) as ws:
            a = (await spawn_msg(ws, env.cwd, "a"))["sid"]
            b = (await spawn_msg(ws, env.cwd, "b", verbose=True))["sid"]
            write_spool(env.spool, a, hook_event_name="SessionStart", session_id="cid-a")
            await wait_t(ws, "ids")
            status_rec(env.spool, a, data={"model": {"id": "claude-opus-5-5", "display_name": "Opus 5.5"},
                                           "effort": {"level": "medium"}})
            await wait_t(ws, "stats")
            await ws.send(snap([
                {"sid": b, "name": "Bee", "slot": None, "minimized": True, "pinned": False},
                {"sid": "ghost", "name": "Gone", "slot": 1, "minimized": False, "pinned": False},
                {"sid": a, "name": "Ay", "slot": 2, "minimized": False, "pinned": True},
            ]))
            data = await wait_file(env.store.path)
            assert data["sessions"] == [
                {"cwd": env.cwd, "name": "Bee", "claudeId": None, "model": None, "effort": None, "verbose": True,
                 "slot": None, "minimized": True, "pinned": False},
                {"cwd": env.cwd, "name": "Ay", "claudeId": "cid-a", "model": "claude-opus-5-5", "effort": "medium",
                 "verbose": False, "slot": 2, "minimized": False, "pinned": True},
            ]
            assert "cid-a" in env.ran.ids()
    finally:
        await env.hub.close()


async def test_resave_on_model_change(tmp_path):
    env = Env(tmp_path)
    url = await env.start()
    try:
        async with connect(url) as ws:
            sid = (await spawn_msg(ws, env.cwd))["sid"]
            await ws.send(snap([{"sid": sid, "name": "x", "slot": 0, "minimized": False, "pinned": False}]))
            await wait_file(env.store.path, lambda d: d["sessions"] and d["sessions"][0]["model"] is None)
            status_rec(env.spool, sid, data={"model": {"id": "claude-haiku-5-5", "display_name": "Haiku 5.5"}})
            await wait_file(env.store.path, lambda d: d["sessions"][0]["model"] == "claude-haiku-5-5")
            write_spool(env.spool, sid, hook_event_name="SessionStart", session_id="cid-9")
            await wait_file(env.store.path, lambda d: d["sessions"][0]["claudeId"] == "cid-9")
    finally:
        await env.hub.close()


async def test_resumed_session_saves_its_launch_model_before_stats(tmp_path):
    env = Env(tmp_path)
    write_transcript(env.root, "id-a", env.cwd, ["qa"])
    url = await env.start()
    try:
        async with connect(url) as ws:
            sid = (await spawn_msg(ws, env.cwd, resume="id-a", model="claude-haiku-5-5", effort="low"))["sid"]
            await ws.send(snap([{"sid": sid, "name": "x", "slot": 0, "minimized": False, "pinned": False}]))
            data = await wait_file(env.store.path)
            rec = data["sessions"][0]
            assert (rec["claudeId"], rec["model"], rec["effort"]) == ("id-a", "claude-haiku-5-5", "low")
    finally:
        await env.hub.close()


async def test_disconnect_does_not_save_an_empty_list(tmp_path):
    env = Env(tmp_path)
    url = await env.start()
    try:
        async with connect(url) as ws:
            sid = (await spawn_msg(ws, env.cwd))["sid"]
            await ws.send(snap([{"sid": sid, "name": "x", "slot": 0, "minimized": False, "pinned": False}]))
            await wait_file(env.store.path, lambda d: len(d["sessions"]) == 1)
            write_spool(env.spool, sid, hook_event_name="SessionStart", session_id="cid-late")
            await wait_t(ws, "ids")
        # the connection closed with a save pending: it goes out with the session, never as an empty list
        data = await wait_file(env.store.path, lambda d: d["sessions"] and d["sessions"][0]["claudeId"] == "cid-late")
        await asyncio.sleep(0.6)
        assert json.loads(env.store.path.read_text(encoding="utf-8")) == data
    finally:
        await env.hub.close()


async def test_conversations_tags_open_and_outside(tmp_path):
    env = Env(tmp_path)
    now = time.time()
    write_transcript(env.root, "live", env.cwd, ["l1"], now - 5)
    write_transcript(env.root, "elsewhere", env.cwd, ["e1", "e2"], now - 10)
    write_transcript(env.root, "ours", env.cwd, ["o1"], now - 20)
    write_transcript(env.root, "old", env.cwd, ["d1"], now - OUTSIDE_SECONDS - 100)
    env.ran.add("ours")
    url = await env.start()
    try:
        async with connect(url) as ws:
            sid = (await spawn_msg(ws, env.cwd, resume="live"))["sid"]
            await ws.send(json.dumps({"t": "conversations", "req": "q1", "cwd": env.cwd}))
            msg = await wait_req(ws, "conversations", "q1")
            items = {r["id"]: r for r in msg["items"]}
            assert [r["id"] for r in msg["items"]] == ["live", "elsewhere", "ours", "old"]
            assert items["live"]["tag"] == "open" and items["live"]["sid"] == sid
            assert items["elsewhere"]["tag"] == "outside" and "sid" not in items["elsewhere"]
            assert items["elsewhere"]["questions"] == ["e1", "e2"] and items["elsewhere"]["count"] == 2
            assert items["ours"]["tag"] is None and items["old"]["tag"] is None
    finally:
        await env.hub.close()


async def test_outside_excludes_ran_and_live(tmp_path):
    env = Env(tmp_path)
    now = time.time()
    other = str(tmp_path / "other")
    write_transcript(env.root, "live", env.cwd, ["l1"], now - 5)
    write_transcript(env.root, "elsewhere", other, ["e1"], now - 10)
    write_transcript(env.root, "ours", env.cwd, ["o1"], now - 20)
    write_transcript(env.root, "old", env.cwd, ["d1"], now - OUTSIDE_SECONDS - 100)
    env.ran.add("ours")
    url = await env.start()
    try:
        async with connect(url) as ws:
            await spawn_msg(ws, env.cwd, resume="live")
            await ws.send(json.dumps({"t": "outside", "req": "o1"}))
            msg = await wait_req(ws, "outside", "o1")
            assert [r["id"] for r in msg["items"]] == ["elsewhere"]
            row = msg["items"][0]
            assert row["cwd"] == other and row["question"] == "e1" and row["answer"] == "re e1"
    finally:
        await env.hub.close()


async def test_ids_message_sent(tmp_path):
    env = Env(tmp_path)
    write_transcript(env.root, "id-r", env.cwd, ["q"])
    url = await env.start()
    try:
        async with connect(url) as ws:
            sid = (await spawn_msg(ws, env.cwd, "a"))["sid"]
            write_spool(env.spool, sid, hook_event_name="SessionStart", session_id="cid-1")
            msg = await wait_t(ws, "ids")
            assert msg == {"t": "ids", "sid": sid, "claudeId": "cid-1"}
            write_spool(env.spool, sid, hook_event_name="SessionStart", session_id="cid-2")
            msg = await wait_t(ws, "ids")
            assert msg == {"t": "ids", "sid": sid, "claudeId": "cid-2"}
            r = (await spawn_msg(ws, env.cwd, "b", resume="id-r"))["sid"]
            msg = await wait_t(ws, "ids")
            assert msg == {"t": "ids", "sid": r, "claudeId": "id-r"}
            for _ in range(60):
                if {"cid-1", "cid-2", "id-r"} <= env.ran.ids():
                    break
                await asyncio.sleep(0.05)
            assert {"cid-1", "cid-2", "id-r"} <= env.ran.ids()
    finally:
        await env.hub.close()


async def test_open_folder_forwarded_to_other_connections(tmp_path):
    env = Env(tmp_path)
    fronted = []
    env.hub = Hub(env.spawns, TOKEN, spool=env.spool, sessions=env.store, ran=env.ran, claude_root=env.root,
                  on_front=lambda: fronted.append(1))
    port = await env.hub.serve()
    url = f"ws://127.0.0.1:{port}/?token={TOKEN}"
    try:
        async with connect(url) as ui, connect(url) as other:
            await other.send(json.dumps({"t": "open_folder", "cwd": env.cwd}))
            assert (await wait_t(other, "open_folder_ok"))["t"] == "open_folder_ok"
            fwd = await wait_t(ui, "open_folder")
            assert fwd["cwd"] == env.cwd
            for _ in range(100):
                if fronted:
                    break
                await asyncio.sleep(0.02)
            assert fronted == [1]
    finally:
        await env.hub.close()


async def test_slow_on_front_does_not_delay_the_reply(tmp_path):
    import threading
    import time
    env = Env(tmp_path)
    release = threading.Event()
    env.hub = Hub(env.spawns, TOKEN, spool=env.spool, sessions=env.store, ran=env.ran, claude_root=env.root,
                  on_front=lambda: release.wait(5))
    port = await env.hub.serve()
    url = f"ws://127.0.0.1:{port}/?token={TOKEN}"
    try:
        async with connect(url) as ws:
            t0 = time.monotonic()
            await ws.send(json.dumps({"t": "open_folder", "cwd": env.cwd}))
            assert (await wait_t(ws, "open_folder_ok"))["t"] == "open_folder_ok"
            assert time.monotonic() - t0 < 1.0
    finally:
        release.set()
        await env.hub.close()


async def test_snapshot_keeps_saved_records_of_tiles_without_a_session(tmp_path):
    env = Env(tmp_path)
    url = await env.start()
    gone = {"cwd": str(tmp_path / "gone"), "name": "Gone", "claudeId": "cid-g", "model": "claude-opus-5-5", "effort": None,
            "verbose": True, "slot": 1, "minimized": False, "pinned": True}
    try:
        async with connect(url) as ws:
            sid = (await spawn_msg(ws, env.cwd))["sid"]
            await ws.send(snap([
                {"saved": gone},
                {"saved": {"name": "no cwd"}},  # invalid: dropped
                {"sid": sid, "name": "Live", "slot": 0, "minimized": False, "pinned": False},
            ]))
            data = await wait_file(env.store.path)
            assert data["sessions"] == [
                gone,
                {"cwd": env.cwd, "name": "Live", "claudeId": None, "model": None, "effort": None, "verbose": False,
                 "slot": 0, "minimized": False, "pinned": False},
            ]
    finally:
        await env.hub.close()


async def test_spawn_exception_is_answered_as_start_failure(tmp_path, monkeypatch):
    import gyrus.server.hub as hub_mod

    def broken(*_a, **_k):
        raise OSError("share went away")

    monkeypatch.setattr(hub_mod, "find_transcript", broken)
    env = Env(tmp_path)
    url = await env.start()
    try:
        async with connect(url) as ws:
            msg = await spawn_msg(ws, env.cwd, "x", resume="id-x")
            assert msg["t"] == "spawn_failed" and msg["reason"] == "start" and "share went away" in msg["message"]
            await ws.send(json.dumps({"t": "spawn", "req": "y"}))  # no cwd at all
            msg = await wait_req(ws, "spawn_failed", "y")
            assert msg["reason"] == "start"
            assert env.spawns.calls == []
    finally:
        await env.hub.close()


def flush_snap(sessions, req, enabled=True):
    return json.dumps({"t": "snapshot", "enabled": enabled, "sessions": sessions, "req": req, "flush": True})


async def test_empty_snapshot_saves_immediately(tmp_path):
    env = Env(tmp_path)
    url = await env.start()
    try:
        async with connect(url) as ws:
            sid = (await spawn_msg(ws, env.cwd))["sid"]
            await ws.send(snap([{"sid": sid, "name": "x", "slot": 0, "minimized": False, "pinned": False}]))
            await wait_file(env.store.path, lambda d: len(d["sessions"]) == 1)
            # Close all sessions: the empty list is written before the hub answers, not a debounce later
            await ws.send(flush_snap([], "q1"))
            ack = await wait_req(ws, "saved", "q1")
            assert ack["ok"] is True
            assert json.loads(env.store.path.read_text(encoding="utf-8"))["sessions"] == []
    finally:
        await env.hub.close()


async def test_flush_snapshot_cancels_the_debounce_and_acks(tmp_path):
    env = Env(tmp_path)
    url = await env.start()
    try:
        async with connect(url) as ws:
            sid = (await spawn_msg(ws, env.cwd))["sid"]
            await ws.send(snap([{"sid": sid, "name": "old", "slot": 0, "minimized": False, "pinned": False}]))
            # Keep: a change still inside its debounce goes out with the flush, at once
            await ws.send(flush_snap([{"sid": sid, "name": "kept", "slot": 1, "minimized": False, "pinned": True}], "q2"))
            ack = await wait_req(ws, "saved", "q2")
            assert ack["ok"] is True
            rec = json.loads(env.store.path.read_text(encoding="utf-8"))["sessions"][0]
            assert (rec["name"], rec["slot"], rec["pinned"]) == ("kept", 1, True)
            assert env.hub._save_timer is None
    finally:
        await env.hub.close()


async def test_flush_snapshot_acks_not_ok_when_nothing_can_be_saved(tmp_path):
    env = Env(tmp_path)
    url = await env.start()
    try:
        async with connect(url) as ws:
            await ws.send(flush_snap([], "q3", enabled=False))
            ack = await wait_req(ws, "saved", "q3")
            assert ack["ok"] is False
            assert not env.store.path.exists()
    finally:
        await env.hub.close()


async def test_flush_snapshot_acks_not_ok_when_the_write_fails(tmp_path, monkeypatch):
    env = Env(tmp_path)

    def boom(records):
        raise OSError("disk full")

    monkeypatch.setattr(env.store, "save", boom)
    url = await env.start()
    try:
        async with connect(url) as ws:
            await ws.send(flush_snap([], "q4"))
            ack = await wait_req(ws, "saved", "q4")
            assert ack["ok"] is False
    finally:
        await env.hub.close()


# ---- v1.0.37: sleep ends a session and hands back its record ----

async def test_sleep_answers_the_record_and_ends_the_session(tmp_path):
    env = Env(tmp_path)
    write_transcript(env.root, "id-a", env.cwd, ["qa"])
    url = await env.start()
    try:
        async with connect(url) as ws:
            sid = (await spawn_msg(ws, env.cwd, resume="id-a", model="claude-haiku-5-5", effort="low", verbose=True))["sid"]
            other = (await spawn_msg(ws, env.cwd, "o"))["sid"]
            await ws.send(json.dumps({"t": "sleep", "sid": sid, "req": "z1"}))
            msg = await wait_req(ws, "slept", "z1")
            assert msg["record"] == {"cwd": env.cwd, "claudeId": "id-a", "model": "claude-haiku-5-5", "effort": "low", "verbose": True,
                                     "autoResume": True}
            for _ in range(50):
                if sid not in env.hub.sessions:
                    break
                await asyncio.sleep(0.05)
            assert sid not in env.hub.sessions and sid not in env.hub.statuses and sid not in env.hub._claude_ids
            assert other in env.hub.sessions and env.hub.sessions[other].is_alive()  # only that session's tree
    finally:
        await env.hub.close()


async def test_sleep_from_another_connection_or_unknown_sid_changes_nothing(tmp_path):
    env = Env(tmp_path)
    url = await env.start()
    try:
        async with connect(url) as ws, connect(url) as intruder:
            sid = (await spawn_msg(ws, env.cwd))["sid"]
            await intruder.send(json.dumps({"t": "sleep", "sid": sid, "req": "x"}))
            assert (await wait_req(intruder, "slept", "x"))["record"] is None
            await intruder.send(json.dumps({"t": "sleep", "sid": "ghost", "req": "y"}))
            assert (await wait_req(intruder, "slept", "y"))["record"] is None
            assert sid in env.hub.sessions
    finally:
        await env.hub.close()


async def test_sleep_of_an_ended_session_still_answers_its_record(tmp_path):
    env = Env(tmp_path)
    env.spawns = lambda sid, cwd, **kw: ["cmd", "/c", "echo hi"]
    url = await env.start()
    try:
        async with connect(url) as ws:
            sid = (await spawn_msg(ws, env.cwd))["sid"]
            await wait_t(ws, "exit")
            await ws.send(json.dumps({"t": "sleep", "sid": sid, "req": "e"}))
            msg = await wait_req(ws, "slept", "e")
            assert msg["record"]["cwd"] == env.cwd and msg["record"]["claudeId"] is None
            assert sid not in env.hub.statuses
    finally:
        await env.hub.close()
