"""Plan 8 hub wiring: agent rows from hooks and the session transcript, sent to the tile's owner."""

import asyncio
import json
import sys
from pathlib import Path

from websockets.asyncio.client import connect

from gyrus.server.hub import Hub
from tests.server.test_hub import SILENT, TOKEN, spawn, wait_status, write_spool
from tests.server.test_hub_persist import spawn_msg

POLL = 0.05  # the agents poll interval in these tests


async def start(spool: Path, argv=SILENT, poll=POLL, factory=None):
    hub = Hub(factory or (lambda sid, cwd, **kw: list(argv)), TOKEN, spool=spool, agent_poll=poll,
              claude_root=spool.parent / "claude-projects")
    port = await hub.serve()
    return hub, f"ws://127.0.0.1:{port}/?token={TOKEN}"


async def wait_agents(ws, sid, pred=lambda rows: True, limit=400):
    for _ in range(limit):
        msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
        if msg["t"] == "agents" and msg["sid"] == sid and pred(msg["rows"]):
            return msg
    raise AssertionError("agents not seen")


def append(path: Path, *recs) -> None:
    with open(path, "a", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")


def bg_launch(tid: str, use_id: str, command: str, description: str):
    use = {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": use_id, "name": "Bash", "input": {"command": command, "description": description}}]}}
    text = f"Command running in background with ID: {tid}. Output is being written to: C:\\x\\{tid}.output. You"
    res = {"type": "user", "timestamp": "2026-10-29T10:00:00.000Z",
           "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": use_id, "content": text}]},
           "toolUseResult": {"stdout": "", "backgroundTaskId": tid}}
    return use, res


def notification(tid: str):
    note = (f"<task-notification>\n<task-id>{tid}</task-id>\n<tool-use-id>x</tool-use-id>\n"
            "<status>completed</status>\n<summary>done</summary>\n</task-notification>")
    return {"type": "user", "message": {"role": "user", "content": note}}


def subagent_start(spool, sid, tmp_path, aid="a1", agent_type="Explore"):
    atp = tmp_path / "proj" / "sess" / "subagents" / f"agent-{aid}.jsonl"
    write_spool(spool, sid, hook_event_name="SubagentStart", agent_id=aid, agent_type=agent_type,
                agent_transcript_path=str(atp))


async def test_subagent_hooks_send_agents(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start(spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_status(ws, sid, "starting")
            subagent_start(spool, sid, tmp_path)
            msg = await wait_agents(ws, sid)
            assert [(r["id"], r["kind"], r["type"]) for r in msg["rows"]] == [("a1", "agent", "Explore")]
            assert set(msg["rows"][0]) == {"id", "kind", "task", "type", "started", "now"}
            write_spool(spool, sid, hook_event_name="SubagentStop", agent_id="a1")
            assert (await wait_agents(ws, sid))["rows"] == []
    finally:
        await hub.close()


async def test_background_command_appears_while_working(tmp_path):
    spool = tmp_path / "spool.jsonl"
    tp = tmp_path / "proj" / "sess.jsonl"
    tp.parent.mkdir(parents=True)
    append(tp, *bg_launch("old", "t0", "sleep 1", "Before Gyrus watched"))  # already there: not listed
    hub, url = await start(spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            write_spool(spool, sid, hook_event_name="SessionStart", session_id="c1", transcript_path=str(tp))
            write_spool(spool, sid, hook_event_name="UserPromptSubmit", session_id="c1", transcript_path=str(tp))
            await wait_status(ws, sid, "working")
            await asyncio.sleep(0.2)  # the watch starts at the transcript's end
            append(tp, *bg_launch("b1", "t1", "npm run dev", "Dev server"))
            msg = await wait_agents(ws, sid, lambda rows: bool(rows))
            assert [(r["id"], r["kind"], r["task"], r["type"]) for r in msg["rows"]] == [
                ("b1", "command", "Dev server", "background command")]
            append(tp, notification("b1"))
            assert (await wait_agents(ws, sid))["rows"] == []
    finally:
        await hub.close()


async def test_stop_scans_the_transcript_once(tmp_path):
    spool = tmp_path / "spool.jsonl"
    tp = tmp_path / "proj" / "sess.jsonl"
    tp.parent.mkdir(parents=True)
    tp.write_text("", encoding="utf-8")
    hub, url = await start(spool, poll=600.0)  # the loop never ticks: only the Stop scan can find it
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            write_spool(spool, sid, hook_event_name="SessionStart", session_id="c1", transcript_path=str(tp))
            await wait_status(ws, sid, "idle")
            await asyncio.sleep(0.2)
            append(tp, *bg_launch("b9", "t9", "make", "Build"))
            write_spool(spool, sid, hook_event_name="Stop", last_assistant_message="ok")
            msg = await wait_agents(ws, sid, lambda rows: bool(rows))
            assert [r["id"] for r in msg["rows"]] == ["b9"]
    finally:
        await hub.close()


async def test_exit_clears_agents(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start(spool, argv=[sys.executable, "-c", "import time; time.sleep(2)"])
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_status(ws, sid, "starting")
            subagent_start(spool, sid, tmp_path)
            await wait_agents(ws, sid, lambda rows: bool(rows))
            seen_empty = False
            for _ in range(400):
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
                if msg["t"] == "agents" and msg["sid"] == sid and msg["rows"] == []:
                    seen_empty = True
                if msg["t"] == "exit":
                    break
            assert seen_empty  # before the exit message
            assert hub._agents.rows(sid) == []
    finally:
        await hub.close()


async def test_restart_clears_agents(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start(spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_status(ws, sid, "starting")
            subagent_start(spool, sid, tmp_path)
            await wait_agents(ws, sid, lambda rows: bool(rows))
            write_spool(spool, sid, hook_event_name="Stop", last_assistant_message="ok")
            await wait_status(ws, sid, "your_turn")
            await ws.send(json.dumps({"t": "control", "sid": sid, "kind": "verbose", "value": "on"}))
            assert (await wait_agents(ws, sid))["rows"] == []
    finally:
        await hub.close()


async def test_no_poll_when_idle(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start(spool)
    calls = []
    real = hub._agents.poll
    hub._agents.poll = lambda working: calls.append(set(working)) or real(working)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_status(ws, sid, "starting")
            await asyncio.sleep(POLL * 8)
            assert calls == []  # no rows, nothing working: not even a thread hop
            write_spool(spool, sid, hook_event_name="UserPromptSubmit")
            await wait_status(ws, sid, "working")
            await asyncio.sleep(POLL * 8)
            assert calls and {sid} in calls and set() in calls  # the transcript every 2nd tick, rows every tick
    finally:
        await hub.close()


async def test_end_forgets_the_tile(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start(spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_status(ws, sid, "starting")
            subagent_start(spool, sid, tmp_path)
            await wait_agents(ws, sid, lambda rows: bool(rows))
        for _ in range(50):
            if sid not in hub.sessions:
                break
            await asyncio.sleep(0.1)
        assert hub._agents.rows(sid) == [] and not hub._agents.has_rows()
    finally:
        await hub.close()


async def test_held_agent_lock_does_not_delay_other_tiles_status(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start(spool)
    try:
        async with connect(url) as ws:
            a = (await spawn_msg(ws, str(tmp_path), "a"))["sid"]
            b = (await spawn_msg(ws, str(tmp_path), "b"))["sid"]
            await wait_status(ws, b, "starting")
            await hub._agent_lock.acquire()  # as a slow poll would
            try:
                subagent_start(spool, a, tmp_path)
                write_spool(spool, b, hook_event_name="UserPromptSubmit")
                await asyncio.wait_for(wait_status(ws, b, "working"), 2)
            finally:
                hub._agent_lock.release()
            msg = await wait_agents(ws, a, lambda rows: bool(rows))
            assert [r["id"] for r in msg["rows"]] == ["a1"]
    finally:
        await hub.close()


async def test_a_failing_tick_does_not_stop_the_poll(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start(spool)
    calls = []
    real = hub._agents.has_rows

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("dictionary changed size during iteration")
        return real()
    hub._agents.has_rows = flaky
    try:
        await asyncio.sleep(POLL * 8)
        assert len(calls) >= 3
    finally:
        await hub.close()


async def test_late_subagent_start_on_ended_tile_is_ignored(tmp_path):
    spool = tmp_path / "spool.jsonl"
    hub, url = await start(spool, argv=[sys.executable, "-c", "pass"])
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            await wait_status(ws, sid, ended=True)
            subagent_start(spool, sid, tmp_path)
            write_spool(spool, sid, hook_event_name="Notification", notification_type="idle_prompt", message="x")
            await asyncio.sleep(0.6)  # both records read and handled
            assert hub._agents.rows(sid) == [] and not hub._agents.has_rows()
    finally:
        await hub.close()


def queued_notification(tid: str):  # real shape: the copy written while Claude is busy (trimmed)
    note = f"<task-notification>\n<task-id>{tid}</task-id>\n<status>completed</status>\n</task-notification>"
    return {"type": "attachment", "attachment": {"type": "queued_command", "prompt": note, "commandMode": "task-notification"}}


async def test_queued_end_notice_removes_the_row_while_idle(tmp_path):
    spool = tmp_path / "spool.jsonl"
    tp = tmp_path / "proj" / "sess.jsonl"
    tp.parent.mkdir(parents=True)
    tp.write_text("", encoding="utf-8")
    hub, url = await start(spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            write_spool(spool, sid, hook_event_name="SessionStart", session_id="c1", transcript_path=str(tp))
            await wait_status(ws, sid, "idle")
            await asyncio.sleep(0.2)
            append(tp, *bg_launch("b1", "t1", "npm run dev", "Dev server"))
            write_spool(spool, sid, hook_event_name="Stop", last_assistant_message="ok")
            await wait_agents(ws, sid, lambda rows: bool(rows))
            append(tp, queued_notification("b1"))  # the tile is not Working
            assert (await wait_agents(ws, sid))["rows"] == []
    finally:
        await hub.close()


async def test_agent_listed_from_subagents_folder_without_hooks(tmp_path):
    spool = tmp_path / "spool.jsonl"
    tp = tmp_path / "proj" / "sess.jsonl"
    tp.parent.mkdir(parents=True)
    tp.write_text("", encoding="utf-8")
    hub, url = await start(spool)
    try:
        async with connect(url) as ws:
            sid = await spawn(ws, tmp_path)
            write_spool(spool, sid, hook_event_name="SessionStart", session_id="c1", transcript_path=str(tp))
            write_spool(spool, sid, hook_event_name="UserPromptSubmit", session_id="c1", transcript_path=str(tp))
            await wait_status(ws, sid, "working")
            await asyncio.sleep(0.2)
            meta = tp.with_suffix("") / "subagents" / "agent-af1.meta.json"
            meta.parent.mkdir(parents=True)
            meta.write_text(json.dumps({"agentType": "Explore", "description": "Find the parser", "requestShape": "sync"}))
            msg = await wait_agents(ws, sid, lambda rows: bool(rows))
            assert [(r["id"], r["task"], r["type"]) for r in msg["rows"]] == [("af1", "Find the parser", "Explore")]
            meta.write_text(json.dumps({"agentType": "Explore", "description": "Find the parser", "finished": True}))
            assert (await wait_agents(ws, sid))["rows"] == []
    finally:
        await hub.close()
