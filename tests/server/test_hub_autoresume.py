"""v1.0.43: auto-resume after a usage limit. The hub shows Claude Code's own wait, covers its gaps by typing "resume"
at the reset (only into an idle session with an empty prompt), and turns it off per session."""

import asyncio
import json
import time

from websockets.asyncio.client import connect

from gyrus import autoresume as ar
from gyrus.usage import Limits
from tests.server.test_hub import (SILENT, Recorder, Spawns, draw_prompt, spawn, start_factory, wait_controls,
                                   wait_idle, wait_status, wait_t, write_spool)
from tests.server.test_hub_persist import Env, spawn_msg, wait_file, wait_req, snap

WAIT_LINE = "Usage limit reached · set to continue automatically at 3:45pm"


def limit_stop(spool, sid):
    write_spool(spool, sid, hook_event_name="StopFailure", error="rate_limit", last_assistant_message="partial")


def notice(spool, sid, kind):
    write_spool(spool, sid, hook_event_name="Notification", notification_type=f"quota_auto_resume_{kind}")


async def started(tmp_path, monkeypatch, grace=0.2, reset_in=-10.0, **spawn_extra):
    """A hub with one idle session whose prompt box is drawn empty; the 5-hour window is full and resets
    reset_in seconds from now (past by default: Gyrus resumes after the grace)."""
    monkeypatch.setattr(ar, "GRACE_SECONDS", grace)
    spool = tmp_path / "spool.jsonl"
    spawns = Spawns()
    hub, url = await start_factory(spawns, spool)
    hub._limits = Limits({"pct": 100, "resets_at": time.time() + reset_in}, {"pct": 50, "resets_at": time.time() + 9e5}, 1.0)
    return hub, url, spool, spawns


async def open_session(ws, tmp_path, hub, spool, **extra):
    await ws.send(json.dumps({"t": "spawn", "cwd": str(tmp_path), "cols": 120, "rows": 30, **extra}))
    sid = (await wait_t(ws, "spawned"))["sid"]
    await wait_idle(ws, spool, sid)
    draw_prompt(hub, sid)
    return sid


async def test_spawn_carries_the_switch(tmp_path, monkeypatch):
    hub, url, spool, spawns = await started(tmp_path, monkeypatch)
    try:
        async with connect(url) as ws:
            a = await open_session(ws, tmp_path, hub, spool)
            b = await open_session(ws, tmp_path, hub, spool, autoResume=False)
            assert spawns.calls == [{}, {"auto_resume": False}]
            assert hub._controls_state(a)["autoResume"] is True and hub._controls_state(b)["autoResume"] is False
    finally:
        await hub.close()


async def test_limit_stop_shows_claudes_wait_until_it_fires(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch, reset_in=3600)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            limit_stop(spool, sid)
            msg = await wait_controls(ws, lambda m: m.get("resumeAt") is not None)
            assert msg["resumeBy"] == "claude" and abs(msg["resumeAt"] - hub._limits.five_hour["resets_at"]) < 1
            assert hub._resume_timer[sid].when() - asyncio.get_running_loop().time() > 3000  # only a backstop: Claude Code resumes it
            notice(spool, sid, "fired")
            await wait_controls(ws, lambda m: m.get("resumeAt") is None)
            assert hub.statuses[sid].state == "working"  # its status went out before the controls
    finally:
        await hub.close()


async def test_stale_gyrus_types_resume_when_idle_and_empty(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            rec = Recorder(hub, sid)
            limit_stop(spool, sid)
            notice(spool, sid, "stale")
            msg = await wait_controls(ws, lambda m: m.get("resumeBy") == "gyrus")
            assert msg["resumeAt"] is not None
            await wait_controls(ws, lambda m: m.get("resumeAt") is None)
            for _ in range(40):
                if "\r" in rec.writes:
                    break
                await asyncio.sleep(0.05)
            assert rec.writes == ["resume", "\r"]
            assert rec.times[1] - rec.times[0] >= 0.03  # Enter as its own write, or Claude takes it as a paste
            assert hub._controls_state(sid)["resumeNote"] is None
    finally:
        await hub.close()


async def test_disabled_by_the_weekly_limit_waits_for_its_reset(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            week = time.time() + 3 * 86400
            hub._limits = Limits({"pct": 20, "resets_at": time.time() + 600}, {"pct": 100, "resets_at": week}, 2.0)
            limit_stop(spool, sid)
            notice(spool, sid, "disabled")
            msg = await wait_controls(ws, lambda m: m.get("resumeBy") == "gyrus")
            assert abs(msg["resumeAt"] - (week + ar.GRACE_SECONDS)) < 1
    finally:
        await hub.close()


async def test_skipped_with_text_in_the_prompt(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            rec = Recorder(hub, sid)
            limit_stop(spool, sid)
            notice(spool, sid, "stale")
            await wait_controls(ws, lambda m: m.get("resumeBy") == "gyrus")
            draw_prompt(hub, sid, "half a thought")  # typed somewhere the hub can't see as keys
            msg = await wait_controls(ws, lambda m: m.get("resumeNote") is not None)
            assert msg["resumeNote"] == "draft" and msg["resumeAt"] is None
            assert rec.writes == []
    finally:
        await hub.close()


async def test_skipped_while_working(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            rec = Recorder(hub, sid)
            limit_stop(spool, sid)
            notice(spool, sid, "stale")
            await wait_controls(ws, lambda m: m.get("resumeBy") == "gyrus")
            hub.statuses[sid] = hub.statuses[sid].__class__("working", time.time(), "")  # e.g. /loop started a turn
            msg = await wait_controls(ws, lambda m: m.get("resumeNote") is not None)
            assert msg["resumeNote"] == "busy" and rec.writes == []
    finally:
        await hub.close()


async def test_a_keystroke_cancels_gyrus_resume(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch, grace=0.5)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            rec = Recorder(hub, sid)
            limit_stop(spool, sid)
            notice(spool, sid, "stale")
            await wait_controls(ws, lambda m: m.get("resumeBy") == "gyrus")
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "x"}))
            await wait_controls(ws, lambda m: m.get("resumeAt") is None)
            await asyncio.sleep(0.8)
            assert "resume" not in rec.writes and sid not in hub._resume_timer
    finally:
        await hub.close()


async def test_focus_reports_do_not_cancel(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch, grace=0.4)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            rec = Recorder(hub, sid)
            limit_stop(spool, sid)
            notice(spool, sid, "stale")
            await wait_controls(ws, lambda m: m.get("resumeBy") == "gyrus")
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "\x1b[O"}))
            for _ in range(40):
                if "\r" in rec.writes:
                    break
                await asyncio.sleep(0.05)
            assert rec.writes[-2:] == ["resume", "\r"]
    finally:
        await hub.close()


async def test_switch_off_cancels_gyrus_resume(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch, grace=0.5)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            rec = Recorder(hub, sid)
            limit_stop(spool, sid)
            notice(spool, sid, "stale")
            await wait_controls(ws, lambda m: m.get("resumeBy") == "gyrus")
            await ws.send(json.dumps({"t": "control", "sid": sid, "kind": "autoresume", "value": "off"}))
            msg = await wait_controls(ws, lambda m: m.get("autoResume") is False)
            assert msg["resumeAt"] is None
            await asyncio.sleep(0.8)
            assert rec.writes == []
    finally:
        await hub.close()


async def test_switch_off_means_no_fallback(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool, autoResume=False)
            rec = Recorder(hub, sid)
            limit_stop(spool, sid)
            notice(spool, sid, "disabled")  # Claude Code's continue is off for this session, as asked
            await asyncio.sleep(0.6)
            assert rec.writes == [] and sid not in hub._resume_timer and hub._controls_state(sid)["resumeAt"] is None
    finally:
        await hub.close()


async def test_switch_on_after_the_limit_schedules_gyrus(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch, reset_in=3600)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool, autoResume=False)
            limit_stop(spool, sid)
            for _ in range(60):
                if sid in hub._limited:
                    break
                await asyncio.sleep(0.05)
            await ws.send(json.dumps({"t": "control", "sid": sid, "kind": "autoresume", "value": "on"}))
            msg = await wait_controls(ws, lambda m: m.get("resumeBy") == "gyrus")  # launched off: Claude Code won't
            assert msg["autoResume"] is True and msg["resumeAt"] > time.time() + 3000
    finally:
        await hub.close()


async def test_switch_off_during_claudes_wait_presses_esc_once_drawn(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch, reset_in=3600)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            rec = Recorder(hub, sid)
            limit_stop(spool, sid)
            await wait_controls(ws, lambda m: m.get("resumeBy") == "claude")
            draw_prompt(hub, sid, "draft", above=(WAIT_LINE,))
            await ws.send(json.dumps({"t": "control", "sid": sid, "kind": "autoresume", "value": "off"}))
            await wait_controls(ws, lambda m: m.get("autoResume") is False)
            assert rec.writes == []  # text in the box: Esc wouldn't cancel the wait
            await asyncio.sleep(0.5)  # the box is seen empty once the last key is old enough
            draw_prompt(hub, sid, None, above=(WAIT_LINE,))  # the user cleared it
            for _ in range(40):
                if rec.writes:
                    break
                await asyncio.sleep(0.05)
            assert rec.writes == ["\x1b"]
            draw_prompt(hub, sid, None, above=(WAIT_LINE,))
            await asyncio.sleep(0.2)
            assert rec.writes == ["\x1b"]  # once
    finally:
        await hub.close()


async def test_off_at_a_limit_stop_on_a_session_launched_on_presses_esc(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch, reset_in=3600)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            await ws.send(json.dumps({"t": "control", "sid": sid, "kind": "autoresume", "value": "off"}))
            await wait_controls(ws, lambda m: m.get("autoResume") is False)
            rec = Recorder(hub, sid)
            limit_stop(spool, sid)
            for _ in range(60):
                if sid in hub._limited:
                    break
                await asyncio.sleep(0.05)
            assert rec.writes == []  # not drawn yet
            draw_prompt(hub, sid, None, above=(WAIT_LINE,))
            assert rec.writes == ["\x1b"]
            assert hub._controls_state(sid)["resumeAt"] is None
    finally:
        await hub.close()


async def test_forget_and_exit_cancel(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch, grace=5.0)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            limit_stop(spool, sid)
            notice(spool, sid, "stale")
            await wait_controls(ws, lambda m: m.get("resumeBy") == "gyrus")
            handle = hub._resume_timer[sid]
            await ws.send(json.dumps({"t": "forget", "sid": sid}))
            for _ in range(40):
                if sid not in hub._resume_timer:
                    break
                await asyncio.sleep(0.05)
            assert sid not in hub._resume_timer and handle.cancelled()
    finally:
        await hub.close()


async def test_no_second_resume_for_the_same_reset(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            rec = Recorder(hub, sid)
            limit_stop(spool, sid)
            notice(spool, sid, "stale")
            for _ in range(60):
                if "\r" in rec.writes:
                    break
                await asyncio.sleep(0.05)
            assert rec.writes == ["resume", "\r"]
            limit_stop(spool, sid)  # the resumed task hit the limit again; the known reset is the one already used
            notice(spool, sid, "disabled")
            msg = await wait_controls(ws, lambda m: m.get("resumeNote") is not None)
            assert msg["resumeNote"] == "again" and sid not in hub._resume_timer
    finally:
        await hub.close()


async def test_other_errors_never_resume(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            write_spool(spool, sid, hook_event_name="StopFailure", error="server_error")
            await wait_status(ws, sid, "your_turn")
            await asyncio.sleep(0.3)
            assert sid not in hub._limited and hub._controls_state(sid)["resumeAt"] is None
    finally:
        await hub.close()


async def test_records_and_sleep_keep_the_switch(tmp_path):
    env = Env(tmp_path)
    url = await env.start()
    try:
        async with connect(url) as ws:
            sid = (await spawn_msg(ws, env.cwd, "a", autoResume=False))["sid"]
            on = (await spawn_msg(ws, env.cwd, "b"))["sid"]
            await ws.send(snap([{"sid": sid, "name": "a", "slot": 0}, {"sid": on, "name": "b", "slot": 1}]))
            data = await wait_file(env.store.path, lambda d: len(d["sessions"]) == 2)
            assert data["sessions"][0]["autoResume"] is False and "autoResume" not in data["sessions"][1]
            assert env.store.load()["sessions"][0]["autoResume"] is False
            await ws.send(json.dumps({"t": "sleep", "sid": sid, "req": "z"}))
            assert (await wait_req(ws, "slept", "z"))["record"]["autoResume"] is False
    finally:
        await env.hub.close()


async def test_verbose_restart_keeps_the_switch(tmp_path, monkeypatch):
    hub, url, spool, spawns = await started(tmp_path, monkeypatch)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool, autoResume=False)
            await ws.send(json.dumps({"t": "control", "sid": sid, "kind": "verbose", "value": "on"}))
            await wait_t(ws, "restarted")
            assert spawns.calls[-1].get("auto_resume") is False and spawns.calls[-1].get("verbose") is True
    finally:
        await hub.close()


async def test_no_resume_into_an_open_menu(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            hub._on_output(sid, "\x1b[H\x1b[2J Select model\r\n > 1. Default\r\n   2. Opus")  # no prompt box drawn
            rec = Recorder(hub, sid)
            limit_stop(spool, sid)
            notice(spool, sid, "stale")
            msg = await wait_controls(ws, lambda m: m.get("resumeNote") is not None)
            assert msg["resumeNote"] == "busy" and rec.writes == []
    finally:
        await hub.close()


async def test_terminal_replies_do_not_cancel(tmp_path, monkeypatch):
    hub, url, spool, _ = await started(tmp_path, monkeypatch, grace=0.4)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            limit_stop(spool, sid)
            notice(spool, sid, "stale")
            await wait_controls(ws, lambda m: m.get("resumeBy") == "gyrus")
            await ws.send(json.dumps({"t": "input", "sid": sid, "data": "\x1b[12;40R"}))  # a cursor-position reply
            await asyncio.sleep(0.1)
            assert sid in hub._resume_timer
    finally:
        await hub.close()


async def test_backstop_when_claude_never_continues(tmp_path, monkeypatch):
    from gyrus.server import hub as hub_mod
    monkeypatch.setattr(hub_mod, "BACKSTOP_SECONDS", 0.2)
    hub, url, spool, _ = await started(tmp_path, monkeypatch, grace=0.1, reset_in=0.1)
    try:
        async with connect(url) as ws:
            sid = await open_session(ws, tmp_path, hub, spool)
            rec = Recorder(hub, sid)
            limit_stop(spool, sid)
            await wait_controls(ws, lambda m: m.get("resumeBy") == "claude")
            await wait_controls(ws, lambda m: m.get("resumeBy") == "gyrus")  # no notice came
            for _ in range(60):
                if "\r" in rec.writes:
                    break
                await asyncio.sleep(0.05)
            assert rec.writes == ["resume", "\r"]
    finally:
        await hub.close()
