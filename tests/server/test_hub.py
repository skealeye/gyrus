import os
import json
import re
import sys
from pathlib import Path

import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from gyrus.server import hub as hub_mod
from gyrus.server.hub import SLASH_GAP_SECONDS, Hub

TOKEN = "ab" * 32

REVERSE = [sys.executable, "-c", "print(input()[::-1])"]
CHILDREN = Path(__file__).parent / "children"
UTF8_SPLIT = [sys.executable, str(CHILDREN / "utf8_split.py")]
FLOOD = [sys.executable, str(CHILDREN / "flood.py")]


async def start(argv):
    hub = Hub(lambda sid, cwd: list(argv), TOKEN)
    port = await hub.serve()
    return hub, f"ws://127.0.0.1:{port}/?token={TOKEN}"


async def collect(ws, sid, until=None, limit=200):
    text = ""
    for _ in range(limit):
        msg = json.loads(await ws.recv())
        if msg["t"] == "output" and msg["sid"] == sid:
            text += msg["data"]
            if until and until in text:
                break
        if msg["t"] == "exit":
            break
    return text


async def spawn(ws, tmp_path):
    await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "cols": 120, "rows": 30}))
    msg = json.loads(await ws.recv())
    assert msg["t"] == "spawned"
    return msg["sid"]


async def test_rejects_missing_token():
    hub, url = await start(["cmd"])
    try:
        async with connect(url.split("?")[0]) as ws:
            with pytest.raises(ConnectionClosed) as exc:
                await ws.recv()
            assert exc.value.rcvd.code == 4401
    finally:
        await hub.close()


async def test_spawn_and_output(tmp_path):
    hub, url = await start(["cmd", "/c", "echo hub-ok"])
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            assert "hub-ok" in await collect(ws, sid)
    finally:
        await hub.close()


async def test_input_roundtrip(tmp_path):
    hub, url = await start(REVERSE)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "abc\r\n"}))
            assert "cba" in await collect(ws, sid, until="cba")
    finally:
        await hub.close()


async def test_output_utf8_split_across_chunks(tmp_path):
    hub, url = await start(UTF8_SPLIT)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            text = await collect(ws, sid, limit=2000)
            assert "⎿ ✓ \U0001f6f0" in text
            assert "�" not in text
    finally:
        await hub.close()


async def test_flood_output_order_preserved(tmp_path):
    hub, url = await start(FLOOD)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            text = await collect(ws, sid, until="L19999", limit=100000)
            nums = [int(n) for n in re.findall(r"L(\d+)", text)]
            assert nums[-1] == 19999
            assert nums == sorted(nums)
            assert len(set(nums)) == 20000
    finally:
        await hub.close()


async def test_spawn_uses_hub_env(tmp_path):
    import os
    env = dict(os.environ, MF_HUB_ENV="from-hub")
    hub = Hub(lambda sid, cwd: ["cmd", "/c", "echo %MF_HUB_ENV%"], TOKEN, env=env)
    port = await hub.serve()
    try:
        async with connect(f"ws://127.0.0.1:{port}/?token={TOKEN}") as ws:
            sid = await spawn(ws, tmp_path)
            assert "from-hub" in await collect(ws, sid)
    finally:
        await hub.close()


async def wait_gone(hub, sid):
    import asyncio
    for _ in range(50):
        if sid not in hub.sessions:
            return
        await asyncio.sleep(0.1)


async def test_disconnect_keeps_sessions_for_a_grace_then_ends_them(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_mod, "ORPHAN_GRACE_SECONDS", 0.5)
    hub, url = await start(["cmd"])
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            session = hub.sessions[sid]
        import asyncio
        await asyncio.sleep(0.2)
        assert sid in hub.sessions  # still there: a reconnecting page can reclaim it
        await wait_gone(hub, sid)
        assert sid not in hub.sessions
        assert not session.is_alive()
    finally:
        await hub.close()


async def test_time_asleep_does_not_count_toward_the_grace(tmp_path, monkeypatch):
    # PC sleep: the monotonic clock (QPC on Windows) jumps by the hours asleep, so a plain call_later timer fires
    # the moment the PC wakes, before the page can reconnect. The grace counts awake time only.
    monkeypatch.setattr(hub_mod, "ORPHAN_GRACE_SECONDS", 0.2)
    awake = [0.0]
    hub = Hub(lambda sid, cwd: ["cmd"], TOKEN, awake_clock=lambda: awake[0])
    port = await hub.serve()
    url = f"ws://127.0.0.1:{port}/?token={TOKEN}"
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
        import asyncio
        await asyncio.sleep(0.6)  # the loop's timers ran out, but the PC was "asleep": no awake time passed
        assert sid in hub.sessions and sid in hub._orphans
        awake[0] = 0.3  # awake past the grace now
        await wait_gone(hub, sid)
        assert sid not in hub.sessions
    finally:
        await hub.close()


async def test_a_second_launch_handing_off_does_not_end_orphaned_sessions(tmp_path):
    hub, url = await start(["cmd"])
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
        import asyncio
        await asyncio.sleep(0.2)
        async with connect(url) as ws2:
            await ws2.send(json.dumps({"t": "open_folder", "cwd": None}))  # gyrus/instance.py hand_off
            await asyncio.wait_for(ws2.recv(), 10)
        await asyncio.sleep(0.2)
        assert sid in hub.sessions and sid in hub._orphans
    finally:
        await hub.close()


async def test_reconnect_reclaims_orphaned_sessions(tmp_path):
    hub, url = await start(["cmd"])
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
        import asyncio
        await asyncio.sleep(0.2)
        async with connect(url) as ws2:
            await ws2.send(json.dumps({"t": "reclaim", "sids": [sid, "nope"]}))
            for _ in range(50):
                msg = json.loads(await asyncio.wait_for(ws2.recv(), 10))
                if msg["t"] == "reclaimed":
                    break
            assert msg["sids"] == [sid]
            assert hub._owners[sid] is not None and sid in hub.sessions and sid not in hub._orphans
    finally:
        await hub.close()


async def test_a_fresh_page_ends_orphaned_sessions(tmp_path):
    hub, url = await start(["cmd"])
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
        import asyncio
        await asyncio.sleep(0.2)
        async with connect(url) as ws2:
            await ws2.send(json.dumps({"t": "summaries"}))  # a reloaded page restores from the file, no reclaim
            await wait_gone(hub, sid)
            assert sid not in hub.sessions
    finally:
        await hub.close()


# ---- status (Plan 2, Task 3) ----

import asyncio


def write_spool(path, sid, kind="hook", **data):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"kind": kind, "sid": sid, "at": 0.0, "data": data}) + "\n")


async def wait_status(ws, sid, state=None, ended=None, limit=400):
    for _ in range(limit):
        msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
        if msg["t"] == "status" and msg["sid"] == sid:
            if (state is None or msg["state"] == state) and (ended is None or msg["ended"] == ended):
                return msg
    raise AssertionError("status not seen")


async def start_spool(argv, spool):
    hub = Hub(lambda sid, cwd: list(argv), TOKEN, spool=spool)
    port = await hub.serve()
    return hub, f"ws://127.0.0.1:{port}/?token={TOKEN}"


async def test_status_follows_spool_events(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            first = await wait_status(ws, sid)
            assert first["state"] == "starting" and first["ended"] is False
            write_spool(spool, sid, hook_event_name="UserPromptSubmit")
            assert (await wait_status(ws, sid, "working"))["state"] == "working"
    finally:
        await hub.close()


async def test_status_event_for_unknown_sid_ignored(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_status(ws, sid, "starting")
            write_spool(spool, "nope", hook_event_name="UserPromptSubmit")
            with open(spool, "a") as f:
                f.write(json.dumps({"kind": "hook", "sid": sid, "at": 0, "data": "junk"}) + "\n")
            write_spool(spool, sid, hook_event_name="UserPromptSubmit")
            msg = await wait_status(ws, sid, "working")
            assert msg["sid"] == sid
    finally:
        await hub.close()


async def test_input_answers_permission(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(REVERSE, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_status(ws, sid, "starting")
            write_spool(spool, sid, hook_event_name="Notification", notification_type="permission_prompt", message="ok?")
            perm = await wait_status(ws, sid, "permission")
            assert perm["message"] == "ok?"
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "1"}))
            await wait_status(ws, sid, "working")
    finally:
        await hub.close()


async def test_dismiss_your_turn_goes_idle(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_status(ws, sid, "starting")
            write_spool(spool, sid, hook_event_name="Stop", last_assistant_message="done")
            await wait_status(ws, sid, "your_turn")
            await ws.send(json.dumps({"t": "dismiss", "sid": sid}))
            await wait_status(ws, sid, "idle")
    finally:
        await hub.close()


async def test_exit_marks_status_ended(tmp_path):
    hub, url = await start(["cmd", "/c", "echo bye"])
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            msg = await wait_status(ws, sid, ended=True)
            assert msg["ended"] is True
            while json.loads(await asyncio.wait_for(ws.recv(), 10))["t"] != "exit":
                pass
    finally:
        await hub.close()


async def test_spawn_failed_carries_req(tmp_path):
    def factory(sid, cwd):
        raise FileNotFoundError("claude not found")
    hub = Hub(factory, TOKEN)
    port = await hub.serve()
    try:
        async with connect(f"ws://127.0.0.1:{port}/?token={TOKEN}") as ws:
            await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "req": "r1"}))
            msg = json.loads(await ws.recv())
            assert msg["t"] == "spawn_failed" and msg["req"] == "r1"
            assert "claude not found" in msg["message"]
    finally:
        await hub.close()


async def test_spawn_failed_reason_claude_when_missing(tmp_path):
    from gyrus.claude_detect import ClaudeMissing

    def factory(sid, cwd):
        raise ClaudeMissing("claude was not found")
    hub = Hub(factory, TOKEN)
    port = await hub.serve()
    try:
        async with connect(f"ws://127.0.0.1:{port}/?token={TOKEN}") as ws:
            await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "req": "r3"}))
            msg = json.loads(await ws.recv())
            assert msg["t"] == "spawn_failed" and msg["reason"] == "claude" and msg["message"]
    finally:
        await hub.close()


async def test_spawn_failed_for_any_error(tmp_path):
    def factory(sid, cwd):
        raise PermissionError("settings.json denied")
    hub = Hub(factory, TOKEN)
    port = await hub.serve()
    try:
        async with connect(f"ws://127.0.0.1:{port}/?token={TOKEN}") as ws:
            await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "req": "r2"}))
            msg = json.loads(await ws.recv())
            assert msg["t"] == "spawn_failed" and msg["req"] == "r2"
            assert "settings.json denied" in msg["message"]
    finally:
        await hub.close()


async def test_spawned_echoes_req(tmp_path):
    hub, url = await start(["cmd"])
    try:
        async with connect(url) as ws:
            await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "req": "r9"}))
            msg = json.loads(await ws.recv())
            assert msg["t"] == "spawned" and msg["req"] == "r9"
    finally:
        await hub.close()


@pytest.mark.parametrize("t", ["input", "resize", "kill", "focus", "dismiss"])
async def test_unknown_sid_error_names_sid(t):
    hub, url = await start(["cmd"])
    try:
        async with connect(url) as ws:
            await ws.send(json.dumps({"t": t, "sid": "ghost", "data": "x", "cols": 1, "rows": 1}))
            msg = json.loads(await ws.recv())
            assert msg == {"t": "error", "sid": "ghost", "message": "unknown session"}
    finally:
        await hub.close()


async def test_spawn_resume_continue_passes_flag_to_factory(tmp_path):
    calls = []

    def factory(sid, cwd, cont=False):
        calls.append(cont)
        return list(REVERSE)
    hub = Hub(factory, TOKEN)
    port = await hub.serve()
    try:
        async with connect(f"ws://127.0.0.1:{port}/?token={TOKEN}") as ws:
            await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "req": "a"}))
            assert json.loads(await ws.recv())["t"] == "spawned"
            await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "req": "b", "resume": "continue"}))
            while True:
                msg = json.loads(await ws.recv())
                if msg["t"] == "spawned" and msg["req"] == "b":
                    break
        assert calls == [False, True]
    finally:
        await hub.close()


async def test_successful_spawn_records_folder(tmp_path):
    seen = []
    hub = Hub(lambda sid, cwd: list(REVERSE), TOKEN, on_spawn=seen.append)
    port = await hub.serve()
    try:
        async with connect(f"ws://127.0.0.1:{port}/?token={TOKEN}") as ws:
            await spawn(ws, tmp_path)
        assert seen == [str(tmp_path)]
    finally:
        await hub.close()


async def test_failed_spawn_does_not_record_folder(tmp_path):
    seen = []
    hub = Hub(lambda sid, cwd: ["definitely-not-a-real-exe-xyz"], TOKEN, on_spawn=seen.append)
    port = await hub.serve()
    try:
        async with connect(f"ws://127.0.0.1:{port}/?token={TOKEN}") as ws:
            await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "cols": 80, "rows": 24}))
            assert json.loads(await ws.recv())["t"] == "spawn_failed"
        assert seen == []
    finally:
        await hub.close()


async def test_conversation_request_returns_exchanges(tmp_path):
    spool = tmp_path / "spool.jsonl"
    tr = tmp_path / "t.jsonl"
    tr.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": "hi there"}}) + "\n"
                  + json.dumps({"type": "assistant", "message": {"role": "assistant",
                                "content": [{"type": "text", "text": "hello"}]}}) + "\n", encoding="utf-8")
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await ws.send(json.dumps({"t": "conversation", "sid": sid}))
            msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
            while msg["t"] != "conversation":
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
            assert msg["exchanges"] == []  # no transcript path known yet
            write_spool(spool, sid, hook_event_name="UserPromptSubmit", transcript_path=str(tr), session_id="s")
            await wait_status(ws, sid, "working")
            await ws.send(json.dumps({"t": "conversation", "sid": sid}))
            msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
            while msg["t"] != "conversation":
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
            assert msg["exchanges"] == [{"question": "hi there", "answer": "hello", "tools": 0, "at": 0.0,
                                       "last": "hello"}]
    finally:
        await hub.close()


async def test_conversation_changed_after_stop(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            write_spool(spool, sid, hook_event_name="Stop", last_assistant_message="done")
            await wait_status(ws, sid, "your_turn")
            for _ in range(400):
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
                if msg["t"] == "conversation_changed":
                    assert msg["sid"] == sid
                    return
            raise AssertionError("conversation_changed not seen")
    finally:
        await hub.close()


def status_rec(spool, sid, at=100.0, data=None):
    with open(spool, "a", encoding="utf-8") as f:
        f.write(json.dumps({"kind": "status", "sid": sid, "at": at, "data": data}) + "\n")


STATUS_DATA = {
    "model": {"id": "claude-opus-5-5", "display_name": "Opus 5.5"}, "effort": {"level": "medium"},
    "cost": {"total_cost_usd": 1.25},
    "context_window": {"total_input_tokens": 58200, "total_output_tokens": 9400, "used_percentage": 34},
    "rate_limits": {"five_hour": {"used_percentage": 10, "resets_at": 5000},
                    "seven_day": {"used_percentage": 3, "resets_at": 90000}},
}


async def wait_t(ws, t, limit=400):
    for _ in range(limit):
        msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
        if msg["t"] == t:
            return msg
    raise AssertionError(f"{t} not seen")


async def test_status_record_sends_stats_to_owner(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            status_rec(spool, "nope", data=STATUS_DATA)
            status_rec(spool, sid, data=STATUS_DATA)
            msg = await wait_t(ws, "stats")
            assert msg["sid"] == sid and msg["model_name"] == "Opus 5.5" and msg["effort"] == "medium"
            assert msg["tokens_in"] == 58200 and msg["tokens_out"] == 9400 and msg["context_pct"] == 34
            assert msg["cost_usd"] == 1.25 and msg["share_5h"] == 0
            assert "_last_5h" not in msg
    finally:
        await hub.close()


async def test_limits_broadcast_and_sent_on_connect(tmp_path):
    from gyrus.usage import Limits, LimitsStore
    spool = tmp_path / "spool.jsonl"
    store = LimitsStore(tmp_path / "limits.json")
    store.save(Limits({"pct": 77, "resets_at": 1}, None, 5.0))
    hub = Hub(lambda sid, cwd: ["cmd"], TOKEN, spool=spool, limits=store)
    port = await hub.serve()
    url = f"ws://127.0.0.1:{port}/?token={TOKEN}"
    try:
        async with connect(url) as ws, connect(url) as other:
            first = await wait_t(ws, "limits")  # from the store, right after auth
            assert first["five_hour"] == {"pct": 77, "resets_at": 1} and first["seven_day"] is None
            await wait_t(other, "limits")
            sid = await spawn(ws, tmp_path)
            status_rec(spool, sid, at=200.0, data=STATUS_DATA)
            for c in (ws, other):
                msg = await wait_t(c, "limits")
                assert msg["five_hour"] == {"pct": 10, "resets_at": 5000}
                assert msg["seven_day"] == {"pct": 3, "resets_at": 90000} and msg["at"] == 200.0
        assert store.load().at == 200.0
        async with connect(url) as late:
            assert (await wait_t(late, "limits"))["at"] == 200.0  # from memory
    finally:
        await hub.close()


async def test_bad_status_record_does_not_stop_hooks(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_status(ws, sid, "starting")
            status_rec(spool, sid, data=None)
            status_rec(spool, sid, data={"context_window": None, "model": None,
                                         "rate_limits": {"five_hour": {"used_percentage": "x"}}})
            write_spool(spool, sid, hook_event_name="UserPromptSubmit")
            assert (await wait_status(ws, sid, "working"))["state"] == "working"
    finally:
        await hub.close()


# ---- controls ----

import time


class Recorder:
    """Replaces a session's write so tests can see exactly what reaches the pty."""
    def __init__(self, hub, sid):
        self.writes = []
        self.times = []
        real = hub.sessions[sid].write
        def write(data):
            self.writes.append(data)
            self.times.append(time.monotonic())
        hub.sessions[sid].write = write
        self.real = real


async def send_control(ws, sid, kind, value=None):
    await ws.send(json.dumps({"t": "control", "sid": sid, "kind": kind, "value": value}))
    return await wait_t(ws, "controls")


async def wait_controls(ws, pred, limit=400):
    for _ in range(limit):
        msg = await wait_t(ws, "controls")
        if pred(msg):
            return msg
    raise AssertionError("controls not seen")


async def wait_idle(ws, spool, sid):
    write_spool(spool, sid, hook_event_name="SessionStart")
    await wait_status(ws, sid, "idle")


async def test_hub_control_sends_when_idle(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            first = await wait_t(ws, "controls")  # initial state, right after spawned
            assert first["sid"] == sid and first["pending"] == {} and first["remote"] is False and first["verbose"] is False
            rec = Recorder(hub, sid)
            await wait_idle(ws, spool, sid)
            msg = await send_control(ws, sid, "effort", "low")
            # body first, Enter as its own write: one burst ending in Enter is taken as a paste
            assert rec.writes == ["/model"] and msg["pending"] == {"effort": "low"}
            msg = await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes[:2] == ["/model", "\r"]  # no picker here: the flow gives up
            assert rec.times[1] - rec.times[0] >= 0.03
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "\x0f"}))  # Ctrl+O typed: a plain key
            msg = await send_control(ws, sid, "verbose", "off")  # already off: nothing to do
            assert msg["verbose"] is False and msg["pending"] == {} and "\x0f" not in rec.writes[:-1]
    finally:
        await hub.close()


async def test_hub_control_pending_then_flushed_on_idle(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = Recorder(hub, sid)
            await wait_idle(ws, spool, sid)
            write_spool(spool, sid, hook_event_name="UserPromptSubmit")
            await wait_status(ws, sid, "working")
            msg = await send_control(ws, sid, "effort", "high")
            assert msg["pending"] == {"effort": "high"} and rec.writes == []
            write_spool(spool, sid, hook_event_name="Stop", last_assistant_message="done")
            msg = await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes[:2] == ["/model", "\r"]
            # a half-typed draft holds it back until Enter
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "hel"}))
            msg = await send_control(ws, sid, "effort", "max")
            assert msg["pending"] == {"effort": "max"}
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "\r"}))
            await asyncio.sleep(0.5)  # Enter submitted a prompt: its turn is about to start, so keep holding
            slash = lambda: [w for w in rec.writes if w.startswith("/")]
            assert slash() == ["/model"]
            write_spool(spool, sid, hook_event_name="UserPromptSubmit")
            await wait_status(ws, sid, "working")
            assert slash() == ["/model"]
            write_spool(spool, sid, hook_event_name="Stop", last_assistant_message="done")
            msg = await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes[-3:] == ["/model", "\r", "\x1b"]  # no picker: Esc
            # cancel goes out even while working
            write_spool(spool, sid, hook_event_name="UserPromptSubmit")
            await wait_status(ws, sid, "working")
            await send_control(ws, sid, "cancel")
            assert rec.writes[-1] == "\x1b"
    finally:
        await hub.close()


async def test_hub_slash_commands_go_out_one_at_a_time(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid)
            await send_control(ws, sid, "model", "Fable 5.2")  # still starting: both pending
            msg = await send_control(ws, sid, "effort", "high")
            assert msg["pending"] == {"model": "Fable 5.2", "effort": "high"}
            await wait_idle(ws, spool, sid)
            msg = await wait_controls(ws, lambda m: m["pending"] == {"effort": "high"})
            assert rec.writes == ["/model", "\r", "\x1b[A", "s"]  # the picker flow is done first
            msg = await wait_controls(ws, lambda m: m["pending"] == {})  # the timer, no sooner than the gap
            assert rec.writes[4:] == ["/model", "\r", "\x1b[C", "s"]
            assert rec.times[4] - rec.times[3] >= SLASH_GAP_SECONDS - 0.02  # the gap starts after the flow
    finally:
        await hub.close()


async def test_hub_pending_dropped_on_exit(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = Recorder(hub, sid)
            msg = await send_control(ws, sid, "model", "Opus 5.5")  # still starting
            assert msg["pending"] == {"model": "Opus 5.5"}
            rec.real("exit\r")  # the pty process exits: that alone ends the tile
            await wait_status(ws, sid, ended=True)
            await asyncio.sleep(0.1)
            assert [w for w in rec.writes if "/model" in w] == [] and hub._queues[sid].pending() == {}
    finally:
        await hub.close()


async def test_hub_resume_keeps_tile_and_follows_new_conversation(tmp_path):
    # Real Claude Code 2.1.312 on /resume: SessionEnd{reason: resume} for the old conversation, then
    # SessionStart{source: resume} for the picked one, in the same live process.
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    old_tp, new_tp = str(tmp_path / "old.jsonl"), str(tmp_path / "new.jsonl")
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            write_spool(spool, sid, hook_event_name="SessionStart", source="startup", session_id="old-id",
                        transcript_path=old_tp)
            await wait_status(ws, sid, "idle")
            rec = Recorder(hub, sid)
            write_spool(spool, sid, hook_event_name="SessionEnd", reason="resume", session_id="old-id",
                        transcript_path=old_tp)
            await asyncio.sleep(0.4)  # the spool is polled; give the hub time to see the SessionEnd
            msg = await send_control(ws, sid, "model", "Opus 5.5")
            assert msg["pending"] == {"model": "Opus 5.5"}  # held while the conversation switches
            assert rec.writes == []
            write_spool(spool, sid, hook_event_name="SessionStart", source="resume", session_id="new-id",
                        transcript_path=new_tp)
            seen_changed = False
            for _ in range(400):
                m = json.loads(await asyncio.wait_for(ws.recv(), 10))
                assert not (m["t"] == "status" and m["sid"] == sid and m["ended"])
                if m["t"] == "conversation_changed" and m["sid"] == sid:
                    seen_changed = True
                    break
            assert seen_changed
            assert hub.statuses[sid].ended is False and sid in hub.sessions
            assert hub._claude_ids[sid] == "new-id" and str(hub._transcripts[sid]) == new_tp
    finally:
        await hub.close()


async def test_hub_control_rejects_bad_values(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            for kind, value in (("model", "gpt"), ("model", "opus"), ("bogus", "x"), ("model", 5), ("remote", {"a": 1})):
                await ws.send(json.dumps({"t": "control", "sid": sid, "kind": kind, "value": value}))
                assert (await wait_t(ws, "error"))["sid"] == sid
            msg = await send_control(ws, sid, "model", "Opus 5.5")  # connection still fine
            assert msg["pending"] == {"model": "Opus 5.5"}
    finally:
        await hub.close()


async def start_projects(argv_log, spool, store):
    def factory(sid, cwd, **extra):
        argv_log.append(extra)
        return ["cmd"]
    hub = Hub(factory, TOKEN, spool=spool, projects=store)
    port = await hub.serve()
    return hub, f"ws://127.0.0.1:{port}/?token={TOKEN}"


async def test_remote_default_launches_with_flag(tmp_path):
    from gyrus.projects import ProjectStore
    store = ProjectStore(tmp_path / "projects.json")
    store.set_remote(str(tmp_path), True)
    log = []
    hub, url = await start_projects(log, tmp_path / "spool.jsonl", store)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            msg = await wait_t(ws, "controls")
            assert msg["remote"] is True and log == [{"remote": True}]
        other = tmp_path / "other"
        other.mkdir()
        async with connect(url) as ws:
            await spawn(ws, other)
            assert (await wait_t(ws, "controls"))["remote"] is False and log[-1] == {}
    finally:
        await hub.close()


async def test_toggle_remote_saves_project_default(tmp_path):
    from gyrus.projects import ProjectStore
    spool = tmp_path / "spool.jsonl"
    store = ProjectStore(tmp_path / "projects.json")
    hub, url = await start_projects([], spool, store)
    key = os.path.normcase(str(tmp_path))
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "remote", "on")
            msg = await wait_controls(ws, lambda m: m["pending"] == {})
            assert msg["remote"] is True and rec.writes == ["/remote-control", "\r"]
            assert store.all()[key]["remote"] is True  # saved once Claude confirmed it
            await asyncio.sleep(0.6)  # slash commands are spaced out
            await send_control(ws, sid, "remote", "off")
            msg = await wait_controls(ws, lambda m: m["pending"] == {})
            # the panel opens on Continue: up twice to Disconnect, confirmed on screen, then Enter
            assert msg["remote"] is False
            assert rec.writes[2:] == ["/remote-control", "\r", "\x1b[A", "\x1b[A", "\r"]
            assert store.all()[key]["remote"] is False
    finally:
        await hub.close()


async def test_hub_submit_skipped_when_user_types(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_mod, "SUBMIT_DELAY_SECONDS", 0.3)
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = Recorder(hub, sid)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "effort", "low")
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "x"}))
            msg = await wait_controls(ws, lambda m: m["pending"] == {})
            await asyncio.sleep(0.4)
            # the body stays in the prompt with the user's typing; no Enter, and the command is dropped
            assert rec.writes == ["/model", "x"]
            assert hub._drafts[sid].empty is False
            await send_control(ws, sid, "model", "Opus 5.5")  # the draft isn't empty: held
            assert rec.writes == ["/model", "x"]
    finally:
        await hub.close()


async def test_hub_submit_skipped_when_session_ends(tmp_path, monkeypatch):
    import dataclasses
    monkeypatch.setattr(hub_mod, "SUBMIT_DELAY_SECONDS", 0.3)
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = Recorder(hub, sid)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "effort", "low")
            hub.statuses[sid] = dataclasses.replace(hub.statuses[sid], ended=True)
            await asyncio.sleep(0.5)
            assert rec.writes == ["/model"]
    finally:
        await hub.close()


async def test_hub_cancel_answers_permission(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = Recorder(hub, sid)
            await wait_idle(ws, spool, sid)
            write_spool(spool, sid, hook_event_name="Notification", notification_type="permission_prompt",
                        message="Allow?")
            await wait_status(ws, sid, "permission")
            await ws.send(json.dumps({"t": "control", "sid": sid, "kind": "cancel", "value": None}))
            assert (await wait_status(ws, sid, "working"))["state"] == "working"
            assert rec.writes == ["\x1b"]
    finally:
        await hub.close()


async def test_share_5h_ignores_rises_while_another_session_works(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)

    def rec5(sid, pct):
        status_rec(spool, sid, data={"rate_limits": {"five_hour": {"used_percentage": pct, "resets_at": 5000}}})

    async def share(ws, sid, want):
        for _ in range(400):
            msg = await wait_t(ws, "stats")
            if msg["sid"] == sid and msg["share_5h"] == want:
                return
        raise AssertionError("stats not seen")

    try:
        async with connect(url) as ws, connect(url) as wsb:
            a = await spawn(ws, tmp_path)
            b = await spawn(wsb, tmp_path)
            rec5(a, 10)
            await share(ws, a, 0)
            write_spool(spool, b, hook_event_name="UserPromptSubmit")
            await wait_status(wsb, b, "working")
            rec5(a, 20)  # b was working: can't say whose 10 points these are
            await asyncio.sleep(0.6)
            assert hub.stats[a].share_5h == 0
            write_spool(spool, b, hook_event_name="Stop", last_assistant_message="done")
            await wait_status(wsb, b, "your_turn")
            rec5(a, 22)  # b worked part of this stretch too
            await asyncio.sleep(0.6)
            assert hub.stats[a].share_5h == 0
            rec5(a, 25)  # nobody else worked since a's last record
            await share(ws, a, 3)
    finally:
        await hub.close()


async def test_limits_do_not_step_back_within_a_window(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            status_rec(spool, sid, at=200.0, data=STATUS_DATA)
            assert (await wait_t(ws, "limits"))["five_hour"]["pct"] == 10
            stale = json.loads(json.dumps(STATUS_DATA))
            stale["rate_limits"]["five_hour"]["used_percentage"] = 7  # an idle session's old value
            status_rec(spool, sid, at=300.0, data=stale)
            msg = await wait_t(ws, "limits")
            assert msg["five_hour"] == {"pct": 10, "resets_at": 5000} and msg["at"] == 300.0
            fresh = json.loads(json.dumps(STATUS_DATA))
            fresh["rate_limits"]["five_hour"] = {"used_percentage": 1, "resets_at": 9000}
            status_rec(spool, sid, at=400.0, data=fresh)
            assert (await wait_t(ws, "limits"))["five_hour"] == {"pct": 1, "resets_at": 9000}
    finally:
        await hub.close()


async def test_bad_record_does_not_drop_rest_of_batch(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_status(ws, sid, "starting")
            await asyncio.sleep(0.3)  # let the poller catch up, so both lines land in one batch
            with open(spool, "a", encoding="utf-8") as f:
                f.write(json.dumps({"kind": "hook", "sid": ["unhashable"], "at": 0.0, "data": {}}) + "\n")
                f.write(json.dumps({"kind": "hook", "sid": sid, "at": 0.0,
                                    "data": {"hook_event_name": "UserPromptSubmit"}}) + "\n")
            assert (await wait_status(ws, sid, "working"))["state"] == "working"
    finally:
        await hub.close()


async def test_remote_follows_confirmation_even_with_focus_report_mid_submit(tmp_path, monkeypatch):
    from gyrus.projects import ProjectStore
    monkeypatch.setattr(hub_mod, "SUBMIT_DELAY_SECONDS", 0.3)
    spool = tmp_path / "spool.jsonl"
    store = ProjectStore(tmp_path / "projects.json")
    hub, url = await start_projects([], spool, store)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "remote", "on")
            # clicking the satellite refocuses the terminal: a focus report arrives inside the delay
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "\x1b[I"}))
            msg = await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes == ["/remote-control", "\x1b[I", "\r"]
            assert msg["remote"] is True and hub._remote[sid] is True
            assert store.all()[os.path.normcase(str(tmp_path))]["remote"] is True
    finally:
        await hub.close()

# ---- model picker and remote flows (fake Claude screens) ----

SILENT = [sys.executable, "-c", "import time; time.sleep(60)"]  # a child that prints nothing over the fake screens

PICKER_ROWS = ["Default (recommended)", "Opus 5.5", "Fable 5.2", "Sonnet 5.5", "Haiku 5.5", "Fable 5.1", "Haiku 4.5",
               "Sonnet 5", "Opus 5", "Fable 5", "Opus 4.8", "Opus 4.7", "Opus 4.6", "Sonnet 4.6"]
PICKER_TOP = 5  # the rest fold under "More models"
MORE = "More models"


class FakeClaude(Recorder):
    """Records writes like Recorder, and answers /model and /remote-control with screens drawn the way
    Claude Code v2.1.326 draws them in Gyrus (home, clear, rows; plain glyphs: ">" cursor, "√" current; older
    models folded under a "More models" row that Enter expands, an older current model listed as row 6 above it;
    window rows shown at a time), fed through the hub's output path. hint="footer" draws v2.1.327's effort line,
    whose "←/→ to adjust" moved into the footer; hint="353" draws v2.1.353's lower-case footers ("↑/↓ to navigate ·
    ... · esc to cancel") and wraps the cursor around the list's ends. With conversation=True "s" asks first, as
    with a warm cache."""

    def __init__(self, hub, sid, current="Sonnet 5.5", remote=False, picker=True, moves=True, consent=False,
                 panel=True, confirm=True, effort="medium", effort_line=True, conversation=False, default_mark=False,
                 hint="line", window=10):
        super().__init__(hub, sid)
        self.effort, self.effort_line, self.conversation, self.default_mark = effort, effort_line, conversation, default_mark
        self.hint, self.window = hint, window
        self.picked_effort = effort
        self.hub, self.sid = hub, sid
        self.current, self.remote = current, remote
        self.current_at_open = current
        self.picker, self.moves, self.consent, self.panel, self.confirm = picker, moves, consent, panel, confirm
        self.menu = None  # "picker" | "panel" | None
        self.cursor = 0  # index into items() while the picker is open
        self.expanded = False
        self.saved_default = None  # a model row's Enter: saves the default (the hub must never do it)
        self.log = ["❯ "]
        self._body = ""
        inner = self.writes

        def write(data):
            inner.append(data)
            self.times.append(time.monotonic())
            self.on_write(data)
        hub.sessions[sid].write = write

    def draw(self, menu_lines=()):
        self.hub._on_output(self.sid, "\x1b[H\x1b[2J" + "\r\n".join([*self.log, *menu_lines]))

    def top(self):
        """The rows above "More models": the top ones, and an older current model."""
        older = self.current_at_open in PICKER_ROWS[PICKER_TOP:]
        return [*PICKER_ROWS[:PICKER_TOP], *([self.current_at_open] if older else [])]

    def items(self):
        top = self.top()
        return [*top, MORE, *([r for r in PICKER_ROWS[PICKER_TOP:] if r not in top] if self.expanded else [])]

    def picker_lines(self):
        items, w = self.items(), self.window
        top = max(0, min(self.cursor - (w - 1), len(items) - w))
        out = ["   Select model", "   Switch between Claude models.", ""]
        if top:
            out.append(f"     ↑ {top} more")
        for i in range(top, min(top + w, len(items))):
            mark = ">" if i == self.cursor else " "
            if items[i] == MORE:
                out.append(f"   {mark} {'▾' if self.expanded else '▸'}   More models")
                continue
            check = " √" if items[i] == self.current else ""
            n = i + 1 if i < items.index(MORE) else i  # numbered on past "More models"
            out.append(f"   {mark} {n}.  {items[i]}{check}   Something")
        if top + w < len(items):
            out.append(f"     ↓ {len(items) - top - w} more")
        if items[self.cursor] == MORE:
            if self.hint == "353":
                return out + ["", f"   ↑/↓ to navigate · enter to {'collapse' if self.expanded else 'expand'} · esc to cancel"]
            return out + ["", f"   Enter to {'collapse' if self.expanded else 'expand'} · Esc to cancel"]
        if self.effort_line:
            label = {"xhigh": "xHigh"}.get(self.picked_effort, self.picked_effort.capitalize())
            out += ["", f"   ◐ {label} effort" + (" ←/→ to adjust" if self.hint in ("line", "353") else "")]
        if self.hint == "353":
            out += ["", "   ↑/↓ to navigate · s to use this session only · enter to save · esc to cancel"]
        elif self.hint == "line":
            out += ["", "   Enter to set as default · s to use this session only · Esc to cancel"]
        else:
            out += ["", "   ←/→ to adjust · s to use this session only · Enter to save · Esc to cancel"]
        return out

    def confirm_switch(self):
        self.menu = None
        changed_effort = self.picked_effort != self.effort
        self.current, self.effort = self.items()[self.cursor], self.picked_effort
        name = self.current + (" (default)" if self.default_mark else "")
        tail = f" with {self.effort} effort" if changed_effort else ""
        self.log += ["❯ /model", f"  ⎿  Set model to {name} for this session only{tail}"] if self.confirm else []
        self.draw()

    def panel_lines(self):
        items = ["Disconnect this session", "Show QR code   Scan with your phone", "Continue"]
        return ["   Remote Control", ""] + [f"   {'❯' if i == self.cursor else ' '} {it}" for i, it in enumerate(items)] \
            + ["", "   Enter to select · Esc to continue"]

    def on_write(self, data):
        if self.menu == "switch":
            if data == "1":
                self.confirm_switch()
            elif data in ("2", "\x1b"):
                self.menu = "picker"
                self.draw(self.picker_lines())
            return
        if self.menu == "picker":
            on = self.items()[self.cursor]
            if data in ("\x1b[A", "\x1b[B") and self.moves:
                step = self.cursor + (1 if data == "\x1b[B" else -1)
                if self.hint == "353":  # the list wraps around at both ends
                    self.cursor = step % len(self.items())
                else:
                    self.cursor = max(0, min(len(self.items()) - 1, step))
                self.draw(self.picker_lines())
            elif data == "\r" and on == MORE:
                self.expanded = not self.expanded
                self.draw(self.picker_lines())
            elif data == "\r":
                self.saved_default = on
            elif on == MORE:
                if data == "\x1b":
                    self.menu = None
                    self.log += ["❯ /model", f"  ⎿  Kept model as {self.current}"]
                    self.draw()
            elif data in ("\x1b[C", "\x1b[D") and self.effort_line:
                order = ["low", "medium", "high", "xhigh", "max"]
                i = order.index(self.picked_effort) + (1 if data == "\x1b[C" else -1)
                self.picked_effort = order[max(0, min(len(order) - 1, i))]
                self.draw(self.picker_lines())
            elif data == "s":
                if self.conversation and on != self.current:
                    self.menu = "switch"
                    self.draw(["   Switch model?", "   Your next response will be slower and use more tokens", "",
                               f"   > 1. Yes, switch to {on}", "     2. No, go back"]
                              + (["", "   enter to confirm · esc to cancel"] if self.hint == "353" else []))
                    return
                if self.conversation and self.picked_effort != self.effort:
                    self.menu = "switch"
                    self.draw(["   Change effort level?", "   Your next response will be slower and use more tokens",
                               "", f"   > 1. Yes, switch to {self.picked_effort}", "     2. No, go back"])
                    return
                self.confirm_switch()
            elif data == "\x1b":
                self.menu = None
                self.picked_effort = self.effort
                self.log += ["❯ /model", f"  ⎿  Kept model as {self.current}"]
                self.draw()
            return
        if self.menu == "panel":
            if data in ("\x1b[A", "\x1b[B"):
                self.cursor = (self.cursor + (1 if data == "\x1b[B" else -1)) % 3
                self.draw(self.panel_lines())
            elif data == "\r" and self.cursor == 0:
                self.menu, self.remote = None, False
                self.log += ["❯ /remote-control", "  ⎿  Remote Control disconnected."]
                self.draw()
            elif data == "\x1b":
                self.menu = None
                self.draw()
            return
        if data == "\r":
            body, self._body = self._body, ""
            if body == "/model" and self.picker:
                self.expanded, self.current_at_open = False, self.current
                self.menu, self.cursor = "picker", self.items().index(self.current)
                self.draw(self.picker_lines())
            elif body == "/remote-control":
                if self.remote and self.panel:
                    self.menu, self.cursor = "panel", 2
                    self.draw(self.panel_lines())
                elif not self.remote and self.consent:
                    self.draw(["   Enable Remote Control?", "   ❯ Enable Remote Control", "     Never mind"])
                elif not self.remote and self.confirm:
                    self.remote = True
                    self.log += ["❯ /remote-control", "  /remote-control is active · Continue here, on your phone"]
                    self.draw()
        elif not data.startswith("\x1b"):
            self._body += data


def after_model(writes):
    return writes[writes.index("/model") + 1:]


async def test_model_flow_picks_row_and_presses_s(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, current="Sonnet 5.5")
            await wait_idle(ws, spool, sid)
            msg = await send_control(ws, sid, "model", "Fable 5.2")
            assert msg["pending"] == {"model": "Fable 5.2"}
            msg = await wait_controls(ws, lambda m: m["pending"] == {})
            # /model alone opens the picker (/model <arg> would save a default); one row up; "s" = this session only
            assert rec.writes == ["/model", "\r", "\x1b[A", "s"]
            assert rec.current == "Fable 5.2"
    finally:
        await hub.close()


async def test_model_flow_expands_more_models_for_an_older_model(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, current="Sonnet 5.5")
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "model", "Sonnet 4.6")  # folded under "More models", then out of view
            await wait_controls(ws, lambda m: m["pending"] == {})
            # down to "More models" (row 4 -> the 6th line), Enter expands it, then 9 more lines down to Sonnet 4.6
            assert rec.writes == ["/model", "\r", *["\x1b[B"] * 2, "\r", *["\x1b[B"] * 9, "s"]
            assert rec.current == "Sonnet 4.6" and rec.saved_default is None
            await asyncio.sleep(0.6)
            # Sonnet 4.6 is now listed as row 6, above "More models" (still collapsed): Haiku 5.5 is one row up
            await send_control(ws, sid, "model", "Haiku 5.5")
            await wait_controls(ws, lambda m: m["pending"] == {})
            assert after_model(rec.writes[1:]) == ["\r", "\x1b[A", "s"]
            assert rec.current == "Haiku 5.5" and rec.saved_default is None
    finally:
        await hub.close()


async def test_model_flow_from_an_older_current_model(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, current="Opus 4.8")  # row 6, then "More models"
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "model", "Sonnet 5.5")
            await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes == ["/model", "\r", *["\x1b[A"] * 2, "s"] and rec.current == "Sonnet 5.5"
            rec.current = rec.current_at_open = "Opus 4.8"
            await asyncio.sleep(0.6)
            mark = len(rec.writes)
            await send_control(ws, sid, "model", "Fable 5.1")  # "More models" is right below; Fable 5.1 first under it
            await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes[mark:] == ["/model", "\r", "\x1b[B", "\r", "\x1b[B", "s"]
            assert rec.current == "Fable 5.1" and rec.saved_default is None
    finally:
        await hub.close()


async def test_model_flow_in_a_short_tile(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, current="Default (recommended)", window=3)  # "More models" below the fold
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "model", "Opus 4.8")
            await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes == ["/model", "\r", *["\x1b[B"] * 5, "\r", *["\x1b[B"] * 6, "s"]
            assert rec.current == "Opus 4.8" and rec.saved_default is None
    finally:
        await hub.close()


async def test_model_flow_escapes_when_picker_never_shows(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_mod, "FLOW_STEP_SECONDS", 0.4)
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, picker=False)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "model", "Fable 5.2")
            err = await wait_t(ws, "error")
            assert err["sid"] == sid and err["kind"] == "model" and "model" in err["message"].lower()
            assert rec.writes == ["/model", "\r", "\x1b"]  # Esc, and never Enter
            assert hub._controls_state(sid)["pending"] == {}
    finally:
        await hub.close()


async def test_model_flow_escapes_when_cursor_not_confirmed(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_mod, "FLOW_STEP_SECONDS", 0.4)
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, moves=False)  # the picker ignores the arrows
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "model", "Opus 5.5")
            err = await wait_t(ws, "error")
            assert err["kind"] == "model"
            after = after_model(rec.writes)
            assert after[0] == "\r" and "\r" not in after[1:] and "s" not in after and after[-1] == "\x1b"
            assert rec.current == "Sonnet 5.5"
    finally:
        await hub.close()


async def test_model_flow_reports_unconfirmed_s(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_mod, "FLOW_STEP_SECONDS", 0.4)
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, confirm=False)  # "s" closes the picker but prints nothing
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "model", "Fable 5.2")
            err = await wait_t(ws, "error")
            assert err["kind"] == "model"
            assert "\r" not in after_model(rec.writes)[1:]
    finally:
        await hub.close()


async def test_model_flow_unknown_picker_order_escapes(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_mod, "FLOW_STEP_SECONDS", 0.4)
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    changed = list(PICKER_ROWS)
    changed[1] = "Opus 9.9"  # the picker changed: off-screen rows can't be trusted
    monkeypatch.setitem(globals(), "PICKER_ROWS", changed)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "model", "Sonnet 4.6")
            err = await wait_t(ws, "error")
            assert err["kind"] == "model"
            assert rec.writes == ["/model", "\r", "\x1b"]
    finally:
        await hub.close()


async def test_remote_on_waits_for_confirmation_text(tmp_path, monkeypatch):
    from gyrus.projects import ProjectStore
    monkeypatch.setattr(hub_mod, "FLOW_STEP_SECONDS", 0.4)
    spool = tmp_path / "spool.jsonl"
    store = ProjectStore(tmp_path / "projects.json")
    hub, url = await start_projects([], spool, store)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, confirm=False)  # Claude never says it's active
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "remote", "on")
            err = await wait_t(ws, "error")
            assert err["kind"] == "remote"
            assert rec.writes == ["/remote-control", "\r", "\x1b"]
            assert hub._remote[sid] is False and os.path.normcase(str(tmp_path)) not in store.all()
    finally:
        await hub.close()


async def test_remote_consent_is_left_to_the_user(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, consent=True)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "remote", "on")
            att = await wait_t(ws, "attention")
            assert att["sid"] == sid
            msg = await wait_controls(ws, lambda m: m["pending"] == {})
            assert msg["remote"] is False
            await asyncio.sleep(0.3)
            assert rec.writes == ["/remote-control", "\r"]  # the dialog isn't answered for the user
            # the user enables it in the terminal: the confirmation flips the satellite on
            rec.log += ["❯ /remote-control", "  /remote-control is active · Continue here"]
            rec.draw()
            msg = await wait_controls(ws, lambda m: m["remote"] is True)
    finally:
        await hub.close()


async def test_remote_off_escapes_when_panel_never_shows(tmp_path, monkeypatch):
    from gyrus.projects import ProjectStore
    monkeypatch.setattr(hub_mod, "FLOW_STEP_SECONDS", 0.4)
    spool = tmp_path / "spool.jsonl"
    store = ProjectStore(tmp_path / "projects.json")
    store.set_remote(str(tmp_path), True)
    hub, url = await start_projects([], spool, store)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, remote=True, panel=False)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "remote", "off")
            err = await wait_t(ws, "error")
            assert err["kind"] == "remote"
            assert rec.writes == ["/remote-control", "\r", "\x1b"]
            assert hub._remote[sid] is True and store.all()[os.path.normcase(str(tmp_path))]["remote"] is True
    finally:
        await hub.close()


async def test_user_typed_remote_control_is_detected(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid)
            await wait_idle(ws, spool, sid)
            # the text alone, with no command run, changes nothing
            rec.log += ["  Claude: /remote-control is active means it's on"]
            rec.draw()
            await asyncio.sleep(0.3)
            assert hub._remote[sid] is False
            for ch in "/remote-control":
                await ws.send(json.dumps({"t": "input", "sid": sid, "data": ch}))
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "\r"}))
            msg = await wait_controls(ws, lambda m: m["remote"] is True)
            assert hub._remote[sid] is True
    finally:
        await hub.close()


async def test_recent_output_is_bounded(tmp_path):
    hub, url = await start(SILENT)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            for _ in range(50):
                hub._on_output(sid, "x" * 10_000)
            assert len(hub._recent[sid]) <= hub_mod.RECENT_OUTPUT_CHARS
    finally:
        await hub.close()


async def test_session_screen_is_replayed_only_when_read(tmp_path):
    hub, url = await start(SILENT)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            hub._on_output(sid, "hello\r\nworld")
            assert hub._screens[sid]._screen.lines()[0] == ""  # output waits, unreplayed
            assert hub._screens[sid].lines()[:2] == ["hello", "world"]  # a reader replays it in full
    finally:
        await hub.close()


# ---- the prompt box read off the screen (v0.4.2) ----

BOX_RULE = "─" * 100


def draw_prompt(hub, sid, text=None, above=("● done",)):
    """Draw the bottom of a Claude Code screen: rule, ❯ line (a dim placeholder when text is None), rule."""
    line = "❯ \x1b[2mTry \"fix lint errors\"\x1b[22m" if text is None else f"❯ {text}"
    hub._on_output(sid, "\x1b[H\x1b[2J" + "\r\n".join([*above, "", BOX_RULE, line, BOX_RULE, "  ⏵⏵ bypass permissions on"]))


async def test_held_control_logs_why_once(tmp_path, monkeypatch, caplog):
    import logging
    monkeypatch.setattr(hub_mod, "DRAFT_RECHECK_SECONDS", 0.05)
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            await wait_idle(ws, spool, sid)
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "h"}))
            draw_prompt(hub, sid, "hi")
            with caplog.at_level(logging.INFO, logger="gyrus.server.hub"):
                await send_control(ws, sid, "remote", "on")
                await asyncio.sleep(0.4)  # several rechecks
            held = [r.getMessage() for r in caplog.records if "held" in r.getMessage()]
            assert len(held) == 1
            assert "draft" in held[0] and "prompt_text='hi'" in held[0] and "draft.empty=False" in held[0]
    finally:
        await hub.close()


async def test_draft_erased_on_screen_lets_pending_go(tmp_path, monkeypatch):
    # Typed then erased (Backspace, or Esc Esc which clears the prompt): the keystrokes alone would keep the
    # change pending forever. The empty prompt box on screen frees it.
    monkeypatch.setattr(hub_mod, "DRAFT_SETTLE_SECONDS", 0.2)
    monkeypatch.setattr(hub_mod, "DRAFT_RECHECK_SECONDS", 0.1)
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = Recorder(hub, sid)
            await wait_idle(ws, spool, sid)
            for data in ("h", "i", "\x1b", "\x1b"):
                await ws.send(json.dumps({"t": "input", "sid": sid, "data": data}))
            draw_prompt(hub, sid, "hi")
            msg = await send_control(ws, sid, "effort", "low")
            assert msg["pending"] == {"effort": "low"} and msg["waiting"] == "draft"
            assert [w for w in rec.writes if w.startswith("/")] == []
            draw_prompt(hub, sid)  # Esc Esc cleared it: only the dim placeholder is left
            msg = await wait_controls(ws, lambda m: m["pending"] == {})
            assert msg["waiting"] is None
            assert rec.writes[-3:] == ["/model", "\r", "\x1b"]
            assert hub._drafts[sid].empty
    finally:
        await hub.close()


async def test_empty_box_right_after_typing_is_not_trusted(tmp_path, monkeypatch):
    # Claude hasn't echoed the key yet: the old, empty box must not let a command in after it.
    monkeypatch.setattr(hub_mod, "DRAFT_SETTLE_SECONDS", 5.0)
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = Recorder(hub, sid)
            await wait_idle(ws, spool, sid)
            draw_prompt(hub, sid)
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "h"}))
            msg = await send_control(ws, sid, "effort", "low")
            assert msg["pending"] == {"effort": "low"} and msg["waiting"] == "draft"
            await asyncio.sleep(0.6)
            assert rec.writes == ["h"]
    finally:
        await hub.close()


async def test_text_in_box_holds_pending_even_when_keys_say_empty(tmp_path):
    # Up recalls an old prompt into the box (or Ctrl+C on a running turn puts the prompt back): the keystrokes
    # say empty, the screen doesn't, and the command must not be typed into that text.
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = Recorder(hub, sid)
            await wait_idle(ws, spool, sid)
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "\x1b[A"}))
            draw_prompt(hub, sid, "/effort high")
            msg = await send_control(ws, sid, "effort", "low")
            assert msg["pending"] == {"effort": "low"} and msg["waiting"] == "draft"
            await asyncio.sleep(0.3)
            assert rec.writes == ["\x1b[A"]
    finally:
        await hub.close()


async def test_waiting_says_busy_while_claude_works(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            first = await wait_t(ws, "controls")
            assert first["waiting"] is None
            await wait_idle(ws, spool, sid)
            write_spool(spool, sid, hook_event_name="UserPromptSubmit")
            await wait_status(ws, sid, "working")
            msg = await send_control(ws, sid, "model", "Opus 5.5")
            assert msg["pending"] == {"model": "Opus 5.5"} and msg["waiting"] == "busy"
    finally:
        await hub.close()


@pytest.mark.parametrize("how", ["typed", "cancel"])
async def test_interrupt_on_screen_ends_the_turn(tmp_path, how):
    # Esc stops a turn without a Stop hook; "⎿ Interrupted" on screen ends it, and pending changes go.
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = Recorder(hub, sid)
            await wait_idle(ws, spool, sid)
            write_spool(spool, sid, hook_event_name="UserPromptSubmit")
            await wait_status(ws, sid, "working")
            draw_prompt(hub, sid, above=("● The History of Tea", "  Interrupted is only a word here"))
            await send_control(ws, sid, "effort", "low")
            if how == "typed":
                await ws.send(json.dumps({"t": "input", "sid": sid, "data": "\x1b"}))
            else:
                await ws.send(json.dumps({"t": "control", "sid": sid, "kind": "cancel", "value": None}))
            await asyncio.sleep(0.3)
            assert hub.statuses[sid].state == "working"  # nothing on screen yet
            draw_prompt(hub, sid, above=("● The History of Tea", "  ⎿  Interrupted · What should Claude do instead?"))
            await wait_status(ws, sid, "your_turn")
            await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes[-3:] == ["/model", "\r", "\x1b"]
    finally:
        await hub.close()


async def test_old_interrupted_line_without_esc_does_nothing(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            await wait_idle(ws, spool, sid)
            write_spool(spool, sid, hook_event_name="UserPromptSubmit")
            await wait_status(ws, sid, "working")
            draw_prompt(hub, sid, above=("  ⎿  Interrupted · What should Claude do instead?",))  # an earlier turn's
            await asyncio.sleep(0.3)
            assert hub.statuses[sid].state == "working"
    finally:
        await hub.close()


async def test_ctrl_c_before_any_reply_puts_the_prompt_back_and_ends_the_turn(tmp_path):
    # Early in a turn, Ctrl+C undoes it: no "Interrupted" line, the prompt goes back into the box.
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            await wait_idle(ws, spool, sid)
            for c in "essay":
                await ws.send(json.dumps({"t": "input", "sid": sid, "data": c}))
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "\r"}))
            write_spool(spool, sid, hook_event_name="UserPromptSubmit")
            await wait_status(ws, sid, "working")
            draw_prompt(hub, sid, "")
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "\x03"}))
            await asyncio.sleep(0.2)
            draw_prompt(hub, sid, "essay")
            await wait_status(ws, sid, "your_turn")
    finally:
        await hub.close()



# ---- v0.4.3: effort in the picker, the "Switch model?" dialog, verbose as a restart ----

async def test_effort_is_set_in_the_picker_for_this_session_only(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, current="Sonnet 5.5", effort="medium")
            await wait_idle(ws, spool, sid)
            msg = await send_control(ws, sid, "effort", "xhigh")
            assert msg["pending"] == {"effort": "xhigh"}
            await wait_controls(ws, lambda m: m["pending"] == {})
            # /effort <level> would save a default; the picker's ←/→ then "s" is this session only, on the same model
            assert rec.writes == ["/model", "\r", "\x1b[C", "\x1b[C", "s"]
            assert rec.current == "Sonnet 5.5" and rec.effort == "xhigh"
            await asyncio.sleep(0.6)
            await send_control(ws, sid, "effort", "low")
            await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes[5:] == ["/model", "\r", *["\x1b[D"] * 3, "s"] and rec.effort == "low"
    finally:
        await hub.close()


async def test_effort_with_the_adjust_hint_in_the_footer(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, current="Opus 5.5", effort="medium", hint="footer")  # v2.1.327
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "effort", "high")
            await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes == ["/model", "\r", "\x1b[C", "s"] and rec.effort == "high"
    finally:
        await hub.close()


async def test_effort_with_the_v2_1_353_lower_case_footer(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, current="Fable 5.2", effort="xhigh", hint="353")
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "effort", "high")
            for _ in range(60):
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
                assert msg["t"] != "error", msg
                if msg["t"] == "controls" and msg["pending"] == {}:
                    break
            assert rec.writes == ["/model", "\r", "\x1b[D", "s"] and rec.effort == "high"
    finally:
        await hub.close()


async def test_model_with_the_v2_1_353_lower_case_footer(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, current="Fable 5.2", hint="353", conversation=True)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "model", "Sonnet 5.5")
            for _ in range(60):
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
                assert msg["t"] != "error", msg
                if msg["t"] == "controls" and msg["pending"] == {}:
                    break
            assert rec.writes == ["/model", "\r", "\x1b[B", "s", "1"]  # "Switch model?" with a warm cache: yes
            assert rec.current == "Sonnet 5.5" and rec.saved_default is None
            # an older model in a short tile: down to "More models", Enter expands it, then on down to the row
            mark = len(rec.writes)
            rec.window = 3
            await send_control(ws, sid, "model", "Opus 4.8")
            await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes[mark:] == ["/model", "\r", "\x1b[B", "\x1b[B", "\r", *["\x1b[B"] * 6, "s", "1"]
            assert rec.current == "Opus 4.8" and rec.saved_default is None
    finally:
        await hub.close()


async def test_change_effort_dialog_is_answered_yes(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, current="Opus 4.8", effort="high", conversation=True)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "effort", "medium")
            for _ in range(60):
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
                assert msg["t"] != "error", msg
                if msg["t"] == "controls" and msg["pending"] == {}:
                    break
            assert rec.writes == ["/model", "\r", "\x1b[D", "s", "1"]  # "1. Yes, switch to medium"
            assert rec.effort == "medium" and rec.current == "Opus 4.8"
    finally:
        await hub.close()


async def test_effort_without_an_effort_line_escapes(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_mod, "FLOW_STEP_SECONDS", 0.3)
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, effort_line=False)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "effort", "high")
            err = await wait_t(ws, "error")
            assert err["kind"] == "effort" and "effort" in err["message"]
            assert rec.writes[-1] == "\x1b" and "s" not in rec.writes
    finally:
        await hub.close()


async def test_effort_moves_the_cursor_back_to_the_current_model(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, current="Sonnet 5.5")
            real = rec.on_write
            def opens_on_row_one(data):  # a picker that opens with the cursor away from the current (✔) row
                real(data)
                if rec.menu == "picker" and data == "\r":
                    rec.cursor = 0
                    rec.draw(rec.picker_lines())
            rec.on_write = opens_on_row_one
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "effort", "high")
            await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes == ["/model", "\r", *["\x1b[B"] * 3, "\x1b[C", "s"]
            assert rec.current == "Sonnet 5.5" and rec.effort == "high"
    finally:
        await hub.close()


async def test_switch_model_dialog_is_answered_yes(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            rec = FakeClaude(hub, sid, current="Sonnet 5.5", conversation=True)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "model", "Haiku 5.5")
            await wait_controls(ws, lambda m: m["pending"] == {})
            assert rec.writes == ["/model", "\r", "\x1b[B", "s", "1"]  # "1. Yes, switch to Haiku 5.5"
            assert rec.current == "Haiku 5.5"
            await asyncio.sleep(0.3)
            assert hub._owners[sid] is not None
    finally:
        await hub.close()


async def test_default_marker_is_not_a_failed_switch(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(SILENT, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            FakeClaude(hub, sid, current="Sonnet 5.5", default_mark=True)
            await wait_idle(ws, spool, sid)
            await send_control(ws, sid, "model", "Fable 5.2")
            for _ in range(60):
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
                assert msg["t"] != "error", msg
                if msg["t"] == "controls" and msg["pending"] == {}:
                    break
    finally:
        await hub.close()


class Spawns:
    """An argv factory that records the keyword arguments of every launch."""
    def __init__(self):
        self.calls = []

    def __call__(self, sid, cwd, **kw):
        self.calls.append(kw)
        return list(SILENT)


async def start_factory(factory, spool, projects=None):
    hub = Hub(factory, TOKEN, spool=spool, projects=projects)
    port = await hub.serve()
    return hub, f"ws://127.0.0.1:{port}/?token={TOKEN}"


async def test_verbose_restarts_the_session_with_resume(tmp_path):
    from gyrus.projects import ProjectStore
    spool = tmp_path / "spool.jsonl"
    store = ProjectStore(tmp_path / "projects.json")
    spawns = Spawns()
    hub, url = await start_factory(spawns, spool, store)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            transcript = tmp_path / "t.jsonl"
            transcript.write_text("{}\n", encoding="utf-8")
            write_spool(spool, sid, hook_event_name="SessionStart", session_id="uuid-1", transcript_path=str(transcript))
            await wait_status(ws, sid, "idle")
            status_rec(spool, sid, data={"session_id": "uuid-1", "model": {"id": "claude-haiku-5-5", "display_name": "Haiku 5.5"},
                                         "effort": {"level": "high"}})
            await wait_t(ws, "stats")
            old = hub.sessions[sid]
            msg = await send_control(ws, sid, "verbose", "on")
            assert msg["pending"] == {"verbose": "on"}
            await wait_t(ws, "restarted")
            msg = await wait_controls(ws, lambda m: m["pending"] == {})
            assert msg["verbose"] is True
            assert spawns.calls[-1] == {"resume": "uuid-1", "verbose": True, "model": "claude-haiku-5-5", "effort": "high"}
            assert hub.sessions[sid] is not old and not old.is_alive()
            assert hub.statuses[sid].state == "starting"
            assert store.all()[os.path.normcase(str(tmp_path))]["verbose"] is True
            # the new session's hooks drive the tile as before
            write_spool(spool, sid, hook_event_name="SessionStart", session_id="uuid-1", source="resume")
            await wait_status(ws, sid, "idle")
            await send_control(ws, sid, "verbose", "off")
            await wait_t(ws, "restarted")
            assert spawns.calls[-1]["verbose"] is False and spawns.calls[-1]["resume"] == "uuid-1"
    finally:
        await hub.close()


async def test_verbose_restart_without_a_conversation_launches_fresh(tmp_path):
    spool = tmp_path / "spool.jsonl"
    spawns = Spawns()
    hub, url = await start_factory(spawns, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            # a session id but no transcript yet (no reply so far): --resume would fail
            write_spool(spool, sid, hook_event_name="SessionStart", session_id="uuid-2",
                        transcript_path=str(tmp_path / "missing.jsonl"))
            await wait_status(ws, sid, "idle")
            await send_control(ws, sid, "verbose", "on")
            await wait_t(ws, "restarted")
            assert spawns.calls[-1] == {"verbose": True}
    finally:
        await hub.close()


async def test_verbose_waits_for_claude_and_a_free_prompt(tmp_path):
    spool = tmp_path / "spool.jsonl"
    spawns = Spawns()
    hub, url = await start_factory(spawns, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_t(ws, "controls")
            await wait_idle(ws, spool, sid)
            write_spool(spool, sid, hook_event_name="UserPromptSubmit")
            await wait_status(ws, sid, "working")
            msg = await send_control(ws, sid, "verbose", "on")
            assert msg["pending"] == {"verbose": "on"} and msg["waiting"] == "busy"
            await asyncio.sleep(0.3)
            assert len(spawns.calls) == 1
            write_spool(spool, sid, hook_event_name="Stop", last_assistant_message="done")
            await wait_t(ws, "restarted")
            assert len(spawns.calls) == 2
    finally:
        await hub.close()


async def test_project_verbose_default_launches_with_flag(tmp_path):
    from gyrus.projects import ProjectStore
    store = ProjectStore(tmp_path / "projects.json")
    store.set_verbose(str(tmp_path), True)
    spawns = Spawns()
    hub, url = await start_factory(spawns, tmp_path / "spool.jsonl", store)
    try:
        async with connect(url) as ws:
            await spawn(ws, tmp_path)
            first = await wait_t(ws, "controls")
            assert first["verbose"] is True and spawns.calls[-1] == {"verbose": True}
    finally:
        await hub.close()


# ---- Plan 6: session summaries and history ----

import time


def write_transcript(path, pairs):
    with open(path, "w", encoding="utf-8") as f:
        for q, a in pairs:
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": q}}) + "\n")
            if a is not None:
                f.write(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
                    {"type": "text", "text": a}]}}) + "\n")


async def wait_summary(ws, sid, pred=lambda m: True, limit=400):
    for _ in range(limit):
        msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
        if msg["t"] == "summary" and msg["sid"] == sid and pred(msg):
            return msg
    raise AssertionError("summary not seen")


def count_summary_calls(monkeypatch):
    calls = []
    real = hub_mod.summary

    def counted(path):
        calls.append(path)
        return real(path)
    monkeypatch.setattr(hub_mod, "summary", counted)
    return calls


async def test_spawn_pushes_an_empty_summary(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            before = time.time()
            sid = await spawn(ws, tmp_path)
            msg = await wait_summary(ws, sid)
            assert {k: msg[k] for k in ("question", "answer", "at", "count")} == {
                "question": None, "answer": None, "at": None, "count": 0}
            assert msg["activity"] >= before - 1
    finally:
        await hub.close()


async def test_status_change_updates_activity_and_pushes_summary(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            first = await wait_summary(ws, sid)
            await asyncio.sleep(0.05)
            before = time.time()
            write_spool(spool, sid, hook_event_name="Notification", notification_type="permission_prompt",
                        message="May I?")
            await wait_status(ws, sid, "permission")
            msg = await wait_summary(ws, sid)
            assert msg["activity"] >= before > first["activity"]
            assert hub._activity[sid] == msg["activity"]
    finally:
        await hub.close()


async def test_conversation_changed_refreshes_the_cached_summary(tmp_path):
    spool = tmp_path / "spool.jsonl"
    tr = tmp_path / "t.jsonl"
    write_transcript(tr, [("first q", "first a")])
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            write_spool(spool, sid, hook_event_name="SessionStart", source="startup", session_id="c",
                        transcript_path=str(tr))
            msg = await wait_summary(ws, sid, lambda m: m["question"] == "first q")
            assert msg["answer"] == "first a" and msg["count"] == 1
            write_transcript(tr, [("first q", "first a"), ("second q", "second a")])
            before = time.time()
            write_spool(spool, sid, hook_event_name="Stop", last_assistant_message="second a")
            msg = await wait_summary(ws, sid, lambda m: m["question"] == "second q")
            assert msg["answer"] == "second a" and msg["count"] == 2 and msg["activity"] >= before
            assert hub._summaries[sid]["question"] == "second q"
    finally:
        await hub.close()


async def test_summary_refresh_is_debounced(tmp_path, monkeypatch):
    calls = count_summary_calls(monkeypatch)
    # a window wider than several spool polls, so the batch coalesces however the polls split it; the
    # post-Stop late read is pushed out of the test's reach (it has its own test)
    monkeypatch.setattr(hub_mod, "SUMMARY_DEBOUNCE_SECONDS", 1.5)
    monkeypatch.setattr(hub_mod, "SUMMARY_LATE_SECONDS", 60.0)
    spool = tmp_path / "spool.jsonl"
    tr = tmp_path / "t.jsonl"
    write_transcript(tr, [("q", "a")])
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_summary(ws, sid)
            with open(spool, "a", encoding="utf-8") as f:  # all well within the debounce window
                for name in ("SessionStart", "UserPromptSubmit", "Stop", "UserPromptSubmit", "Stop"):
                    f.write(json.dumps({"kind": "hook", "sid": sid, "at": 0.0, "data": {
                        "hook_event_name": name, "transcript_path": str(tr), "session_id": "c"}}) + "\n")
            await wait_summary(ws, sid, lambda m: m["question"] == "q")
            await asyncio.sleep(0.5)
            assert len(calls) == 1 and len(hub._summary_timers) == 0
    finally:
        await hub.close()


async def test_clear_switches_transcript_and_the_summary_follows(tmp_path):
    spool = tmp_path / "spool.jsonl"
    old_tp, new_tp = tmp_path / "old.jsonl", tmp_path / "new.jsonl"
    write_transcript(old_tp, [("old q", "old a")])
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            write_spool(spool, sid, hook_event_name="SessionStart", source="startup", session_id="old",
                        transcript_path=str(old_tp))
            await wait_summary(ws, sid, lambda m: m["question"] == "old q")
            write_spool(spool, sid, hook_event_name="SessionEnd", reason="clear", session_id="old",
                        transcript_path=str(old_tp))
            write_spool(spool, sid, hook_event_name="SessionStart", source="clear", session_id="new",
                        transcript_path=str(new_tp))  # not written yet: nothing asked in it so far
            msg = await wait_summary(ws, sid, lambda m: m["question"] is None)
            assert msg["count"] == 0 and msg["answer"] is None
            write_transcript(new_tp, [("new q", None)])
            write_spool(spool, sid, hook_event_name="UserPromptSubmit", session_id="new", transcript_path=str(new_tp))
            msg = await wait_summary(ws, sid, lambda m: m["question"] == "new q")
            assert msg["answer"] == "" and msg["count"] == 1
    finally:
        await hub.close()


async def test_summaries_are_served_from_the_cache(tmp_path, monkeypatch):
    calls = count_summary_calls(monkeypatch)
    spool = tmp_path / "spool.jsonl"
    tr = tmp_path / "t.jsonl"
    write_transcript(tr, [("cached q", "cached a")])
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "cols": 120, "rows": 30}))
            bare = (await wait_t(ws, "spawned"))["sid"]  # no transcript yet
            write_spool(spool, sid, hook_event_name="SessionStart", source="startup", session_id="c",
                        transcript_path=str(tr))
            await wait_summary(ws, sid, lambda m: m["question"] == "cached q")
            for _ in range(100):  # let any read still scheduled or in flight finish first
                if not hub._summary_timers and not hub._summary_late:
                    break
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.3)
            n = len(calls)
            monkeypatch.setattr(hub_mod, "conversation", None)  # any transcript read would fail loudly
            monkeypatch.setattr(hub_mod, "history", None)
            await ws.send(json.dumps({"t": "summaries"}))
            msg = await wait_t(ws, "summaries")
            assert len(calls) == n
            items = {i["sid"]: i for i in msg["items"]}
            assert set(items) == {sid, bare}
            assert {k: items[sid][k] for k in ("question", "answer", "count")} == {
                "question": "cached q", "answer": "cached a", "count": 1}
            assert items[bare]["question"] is None and items[bare]["answer"] is None and items[bare]["count"] == 0
            assert isinstance(items[bare]["activity"], float) and items[sid]["activity"] == hub._activity[sid]
    finally:
        await hub.close()


async def test_history_returns_at_most_200_exchanges(tmp_path):
    spool = tmp_path / "spool.jsonl"
    tr = tmp_path / "t.jsonl"
    write_transcript(tr, [(f"q{i}", f"a{i}") for i in range(230)])
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await ws.send(json.dumps({"t": "history", "sid": sid}))
            msg = await wait_t(ws, "history")
            assert msg == {"t": "history", "sid": sid, "exchanges": []}
            write_spool(spool, sid, hook_event_name="SessionStart", source="startup", session_id="c",
                        transcript_path=str(tr))
            await wait_summary(ws, sid, lambda m: m["count"] == 200)
            await ws.send(json.dumps({"t": "history", "sid": sid}))
            msg = await wait_t(ws, "history")
            ex = msg["exchanges"]
            assert len(ex) == 200 and ex[0]["question"] == "q30" and ex[-1]["question"] == "q229"
            assert ex[-1] == {"question": "q229", "answer": "a229", "tools": 0, "at": 0.0, "last": "a229"}
    finally:
        await hub.close()


async def test_history_still_answers_after_claude_exits(tmp_path):
    spool = tmp_path / "spool.jsonl"
    tr = tmp_path / "t.jsonl"
    write_transcript(tr, [("q", "a")])
    hub, url = await start_spool(["cmd", "/c", "exit 0"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            write_spool(spool, sid, hook_event_name="SessionStart", source="startup", session_id="c",
                        transcript_path=str(tr))
            await wait_t(ws, "exit")
            for _ in range(100):
                if sid not in hub.sessions and hub._transcripts.get(sid) == tr:
                    break
                await asyncio.sleep(0.05)
            assert sid not in hub.sessions
            await ws.send(json.dumps({"t": "history", "sid": sid}))
            msg = await wait_t(ws, "history")
            assert [e["question"] for e in msg["exchanges"]] == ["q"]
    finally:
        await hub.close()


async def test_summary_catches_a_transcript_written_after_the_first_read(tmp_path, monkeypatch):
    calls = count_summary_calls(monkeypatch)
    monkeypatch.setattr(hub_mod, "SUMMARY_LATE_SECONDS", 1.0)
    spool = tmp_path / "spool.jsonl"
    tr = tmp_path / "t.jsonl"
    write_transcript(tr, [("q", "working on it")])
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            write_spool(spool, sid, hook_event_name="UserPromptSubmit", session_id="c", transcript_path=str(tr))
            await wait_summary(ws, sid, lambda m: m["answer"] == "working on it")
            write_spool(spool, sid, hook_event_name="Stop", session_id="c", transcript_path=str(tr))
            for _ in range(100):  # the first post-Stop read happens before Claude flushes its final text
                if len(calls) >= 2:
                    break
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.1)
            write_transcript(tr, [("q", "working on it"), (None, "All done.")])
            msg = await wait_summary(ws, sid, lambda m: m["answer"] == "All done.")  # no further hook
            assert msg["question"] == "q" and len(calls) == 3
            assert hub._summaries[sid]["answer"] == "All done."
    finally:
        await hub.close()


async def test_close_cancels_pending_summary_reads(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_mod, "SUMMARY_DEBOUNCE_SECONDS", 30.0)
    spool = tmp_path / "spool.jsonl"
    hub, url = await start_spool(["cmd"], spool)
    async with connect(url) as ws:
        sid = await spawn(ws, tmp_path)
        write_spool(spool, sid, hook_event_name="Stop", session_id="c", transcript_path=str(tmp_path / "t.jsonl"))
        for _ in range(100):
            if sid in hub._summary_timers and sid in hub._summary_late:
                break
            await asyncio.sleep(0.05)
        timers = [hub._summary_timers[sid], hub._summary_late[sid]]
        await hub.close()
    assert all(t.cancelled() for t in timers)
    assert not hub._summary_timers and not hub._summary_late


async def test_input_is_handled_while_a_history_read_is_in_flight(tmp_path, monkeypatch):
    """A long transcript read must not hold up keystrokes: history (and conversation) run off the message loop."""
    import threading
    gate = threading.Event()
    real = hub_mod.history

    def slow_history(path):
        gate.wait(10)
        return real(path)

    monkeypatch.setattr(hub_mod, "history", slow_history)
    spool = tmp_path / "spool.jsonl"
    tr = tmp_path / "t.jsonl"
    write_transcript(tr, [("q", "a")])
    hub, url = await start_spool(REVERSE, spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            write_spool(spool, sid, hook_event_name="SessionStart", source="startup", session_id="c",
                        transcript_path=str(tr))
            for _ in range(100):
                if hub._transcripts.get(sid) == tr:
                    break
                await asyncio.sleep(0.05)
            await ws.send(json.dumps({"t": "history", "sid": sid}))
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "olleh\r"}))
            text = await asyncio.wait_for(collect(ws, sid, until="hello"), 10)
            assert "hello" in text  # echoed back while the history read is still blocked
            gate.set()
            msg = await wait_t(ws, "history")
            assert [e["question"] for e in msg["exchanges"]] == ["q"]
    finally:
        gate.set()
        await hub.close()


async def test_replies_for_one_session_go_out_in_request_order(tmp_path, monkeypatch):
    """Reads run off the message loop; a slow first read must still answer before a fast second one for the same
    session and kind (replies carry no request id, so the client matches them in order)."""
    import threading
    from gyrus.transcript import Exchange
    gate = threading.Event()
    calls = []

    def fake_history(path):
        n = len(calls)
        calls.append(n)
        if n == 0:
            gate.wait(10)
        return [Exchange(question=f"read{n}", answer="", tools=0, at=0.0, last="")]

    monkeypatch.setattr(hub_mod, "history", fake_history)
    spool = tmp_path / "spool.jsonl"
    tr = tmp_path / "t.jsonl"
    write_transcript(tr, [("q", "a")])
    hub, url = await start_spool(["cmd"], spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            write_spool(spool, sid, hook_event_name="SessionStart", source="startup", session_id="c",
                        transcript_path=str(tr))
            for _ in range(100):
                if hub._transcripts.get(sid) == tr:
                    break
                await asyncio.sleep(0.05)
            await ws.send(json.dumps({"t": "history", "sid": sid}))
            await ws.send(json.dumps({"t": "history", "sid": sid}))
            await asyncio.sleep(0.5)  # unordered, the fast second read would have answered by now
            gate.set()
            first = await wait_t(ws, "history")
            second = await wait_t(ws, "history")
            assert [first["exchanges"][0]["question"], second["exchanges"][0]["question"]] == ["read0", "read1"]
    finally:
        gate.set()
        await hub.close()


# ---- v1.0.7: starting a session runs off the event loop ----

class SlowSpawns:
    """An argv factory that blocks its thread like a slow claude lookup would."""
    def __init__(self, delay):
        self.delay = delay
        self.threads = []

    def __call__(self, sid, cwd, **kw):
        import threading
        import time as _t
        self.threads.append(threading.current_thread())
        _t.sleep(self.delay)
        return list(SILENT)


async def test_spawn_does_not_block_the_event_loop(tmp_path):
    import threading
    slow = SlowSpawns(0.5)
    hub = Hub(slow, TOKEN)
    port = await hub.serve()
    gaps = []
    stop = False

    async def ticker():
        last = time.monotonic()
        while not stop:
            await asyncio.sleep(0.01)
            now = time.monotonic()
            gaps.append(now - last)
            last = now

    task = asyncio.create_task(ticker())
    try:
        async with connect(f"ws://127.0.0.1:{port}/?token={TOKEN}") as ws:
            await spawn(ws, tmp_path)
        assert slow.threads and slow.threads[0] is not threading.main_thread()
        assert max(gaps) < 0.25  # the 0.5 s factory ran on a worker thread
    finally:
        stop = True
        await task
        await hub.close()


async def test_spawned_ack_comes_before_anything_else_for_the_sid(tmp_path):
    hub, url = await start(["cmd", "/c", "echo order-ok"])
    try:
        async with connect(url) as ws:
            await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "req": 7}))
            seen = []
            for _ in range(200):
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
                if msg.get("sid") is not None or msg["t"] == "spawned":
                    seen.append(msg["t"])
                if msg["t"] == "exit":
                    break
            assert seen[0] == "spawned" and "output" in seen and seen[-1] == "exit"
    finally:
        await hub.close()


async def test_consecutive_spawns_answer_in_order_with_their_own_sessions(tmp_path):
    hub, url = await start(SILENT)
    try:
        async with connect(url) as ws:
            for req in range(5):
                await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "req": req}))
            acks = []
            while len(acks) < 5:
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
                if msg["t"] == "spawned":
                    acks.append(msg)
            assert [a["req"] for a in acks] == [0, 1, 2, 3, 4]
            assert len({a["sid"] for a in acks}) == 5 and set(hub.sessions) == {a["sid"] for a in acks}
    finally:
        await hub.close()


async def test_connection_closing_during_a_spawn_leaves_no_session_running(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_mod, "ORPHAN_GRACE_SECONDS", 0.2)
    started = []
    real = hub_mod.PtySession

    class Recording(real):
        def start(self):
            super().start()
            started.append(self)

    monkeypatch.setattr(hub_mod, "PtySession", Recording)
    hub = Hub(SlowSpawns(0.6), TOKEN)
    port = await hub.serve()
    try:
        async with connect(f"ws://127.0.0.1:{port}/?token={TOKEN}") as ws:
            await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "req": 1}))
            await asyncio.sleep(0.1)  # the spawn is on its worker thread now
        deadline = time.monotonic() + 5
        while (not started or hub.sessions) and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)
        assert started and not hub.sessions and not hub._owners
        assert not any(s.is_alive() for s in started)
    finally:
        await hub.close()


async def test_cancelled_spawn_reaps_the_session_its_thread_started(tmp_path, monkeypatch):
    started = []
    real = hub_mod.PtySession

    class Recording(real):
        def start(self):
            super().start()
            started.append(self)

    monkeypatch.setattr(hub_mod, "PtySession", Recording)
    hub = Hub(SlowSpawns(0.4), TOKEN)
    try:
        task = asyncio.create_task(hub._start_session("sid1", str(tmp_path), {}, 80, 24))
        await asyncio.sleep(0.1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        deadline = time.monotonic() + 5
        while not started and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)
        assert started and not started[0].is_alive()
    finally:
        await hub.close()


async def test_kill_right_after_the_spawn_ack_ends_that_session(tmp_path):
    hub, url = await start(SILENT)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await ws.send(json.dumps({"t": "kill", "sid": sid}))
            msg = await wait_t(ws, "exit")
            assert msg["sid"] == sid
    finally:
        await hub.close()


async def test_websocket_has_no_keepalive_ping_and_no_compression():
    """Loopback: a ping timeout would close the socket and kill every session, so none is sent."""
    hub, url = await start(["cmd"])
    try:
        async with connect(url) as ws:
            await ws.send(json.dumps({"t": "summaries"}))
            await wait_t(ws, "summaries")
            assert ws.protocol.extensions == []  # permessage-deflate not negotiated
            (server_side,) = list(hub._server.connections)
            assert server_side.ping_interval is None and server_side.ping_timeout is not None
            assert server_side.protocol.extensions == []
    finally:
        await hub.close()


# ---- v1.0.8: a closed tile's state is freed ----

def _holds(hub, sid):
    """Names of the hub's per-session containers that still mention sid."""
    found = []
    for name, value in vars(hub).items():
        if isinstance(value, dict) and any(k == sid or (isinstance(k, tuple) and sid in k) for k in value):
            found.append(name)
    return found


async def test_forget_frees_all_state_of_a_closed_tile(tmp_path):
    hub, url = await start(["cmd"])
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            hub._claude_ids[sid] = "cid-1"
            hub._transcripts[sid] = tmp_path / "t.jsonl"
            assert _holds(hub, sid)
            await ws.send(json.dumps({"t": "forget", "sid": sid}))
            for _ in range(50):
                if not _holds(hub, sid):
                    break
                await asyncio.sleep(0.1)
            assert _holds(hub, sid) == []
            assert sid not in hub._pumps
            await ws.send(json.dumps({"t": "summaries"}))
            while True:
                msg = json.loads(await ws.recv())
                if msg["t"] == "summaries":
                    assert msg["items"] == []
                    break
    finally:
        await hub.close()


async def test_forget_of_an_ended_session_and_unknown_sid_is_quiet(tmp_path):
    hub, url = await start(["cmd", "/c", "echo hi"])
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await collect(ws, sid)  # until exit
            assert sid in hub.statuses
            await ws.send(json.dumps({"t": "forget", "sid": sid}))
            await ws.send(json.dumps({"t": "forget", "sid": "ghost"}))
            await ws.send(json.dumps({"t": "summaries"}))
            while True:
                msg = json.loads(await ws.recv())
                assert msg["t"] != "error"
                if msg["t"] == "summaries":
                    break
            assert _holds(hub, sid) == []
    finally:
        await hub.close()


async def test_a_forgotten_tile_is_no_longer_reported_open(tmp_path):
    hub, url = await start(["cmd"])
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            hub._claude_ids[sid] = "cid-1"
            await ws.send(json.dumps({"t": "forget", "sid": sid}))
            for _ in range(50):
                if sid not in hub._claude_ids:
                    break
                await asyncio.sleep(0.1)
            assert "cid-1" not in hub._claude_ids.values()
    finally:
        await hub.close()


async def test_only_the_owning_connection_can_forget(tmp_path):
    hub, url = await start(["cmd"])
    try:
        async with connect(url) as ws, connect(url) as other:
            sid = await spawn(ws, tmp_path)
            await other.send(json.dumps({"t": "forget", "sid": sid}))
            await other.send(json.dumps({"t": "summaries"}))
            await other.recv()
            assert sid in hub.sessions
    finally:
        await hub.close()


# ---- v1.0.8: the output pump survives errors and always reports the exit ----

class _FakeSession:
    def __init__(self, chunks):
        self.chunks, self.exit_code = list(chunks), 7
        self.cols, self.rows = 80, 24

    def read(self, timeout=0.0):
        return self.chunks.pop(0) if self.chunks else b""

    def finished(self):
        return not self.chunks


class _FakeWs:
    def __init__(self, fail=None):
        self.sent, self.fail = [], fail

    async def send(self, raw):
        if self.fail is not None:
            exc, self.fail = self.fail, None
            raise exc
        self.sent.append(json.loads(raw))


def _pump_hub():
    return Hub(lambda sid, cwd: [], TOKEN)


async def test_pump_survives_an_error_in_output_bookkeeping():
    hub, ws = _pump_hub(), _FakeWs()
    calls = []

    def boom(sid, text):
        calls.append(text)
        if len(calls) == 1:
            raise RuntimeError("bookkeeping")

    hub._on_output = boom
    await hub._pump(ws, "s1", _FakeSession([b"one", b"two"]))
    assert [m["data"] for m in ws.sent if m["t"] == "output"] == ["one", "two"]
    assert ws.sent[-1] == {"t": "exit", "sid": "s1", "code": 7}


async def test_pump_survives_a_failed_send_and_reports_exit():
    hub, ws = _pump_hub(), _FakeWs(fail=OSError("send"))
    await hub._pump(ws, "s1", _FakeSession([b"one", b"two"]))
    assert [m["data"] for m in ws.sent if m["t"] == "output"] == ["two"]
    assert ws.sent[-1]["t"] == "exit"


async def test_pump_ends_quietly_on_a_closed_connection():
    from websockets.exceptions import ConnectionClosedOK
    hub, ws = _pump_hub(), _FakeWs(fail=ConnectionClosedOK(None, None))
    s = _FakeSession([b"one", b"two"])
    hub.sessions["s1"] = s
    await hub._pump(ws, "s1", s)
    assert "s1" not in hub.sessions


async def test_a_cancelled_pump_reports_no_exit():
    hub, ws = _pump_hub(), _FakeWs()

    class Slow(_FakeSession):
        def read(self, timeout=0.0):
            import time
            time.sleep(0.05)
            return b"x"

        def finished(self):
            return False

    task = asyncio.create_task(hub._pump(ws, "s1", Slow([])))
    await asyncio.sleep(0.2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert all(m["t"] != "exit" for m in ws.sent)


async def test_forgetting_a_tile_calls_on_forget_for_its_files(tmp_path):
    forgotten = []
    hub = Hub(lambda sid, cwd: ["cmd"], TOKEN, on_forget=forgotten.append)
    port = await hub.serve()
    try:
        async with connect(f"ws://127.0.0.1:{port}/?token={TOKEN}") as ws:
            sid = await spawn(ws, tmp_path)
            await ws.send(json.dumps({"t": "forget", "sid": sid}))
            for _ in range(50):
                if forgotten:
                    break
                await asyncio.sleep(0.1)
            assert forgotten == [sid]
    finally:
        await hub.close()


async def test_a_dropped_connection_also_cleans_up_its_sessions_files(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_mod, "ORPHAN_GRACE_SECONDS", 0.2)
    forgotten = []
    hub = Hub(lambda sid, cwd: ["cmd"], TOKEN, on_forget=forgotten.append)
    port = await hub.serve()
    try:
        async with connect(f"ws://127.0.0.1:{port}/?token={TOKEN}") as ws:
            sid = await spawn(ws, tmp_path)
        for _ in range(50):
            if forgotten:
                break
            await asyncio.sleep(0.1)
        assert forgotten == [sid]
    finally:
        await hub.close()
