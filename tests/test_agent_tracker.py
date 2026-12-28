import json
from pathlib import Path

from gyrus import agents
from gyrus.agents import AgentTracker


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def _append(path: Path, recs):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")
    return path


def _result(tool_use_id, text, tur):
    return {"type": "user", "timestamp": "2026-10-29T10:00:00.000Z",
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_use_id, "content": text}]},
            "toolUseResult": tur}


def _bash_use(tid, command, **extra):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": command, **extra}}]}}


def _note(task_id):
    return {"type": "user", "message": {"role": "user", "content":
            f"<task-notification>\n<task-id>{task_id}</task-id>\n<status>completed</status>\n</task-notification>"}}


def _agent_tr(path: Path, tool="Read", **inp):
    return _append(path, [{"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": "x", "name": tool, "input": inp}]}}])


def _start(tr, aid, **extra):
    return {"hook_event_name": "SubagentStart", "agent_id": aid, "agent_type": "", "transcript_path": str(tr), **extra}


def _stop(tr, aid):
    return {"hook_event_name": "SubagentStop", "agent_id": aid, "transcript_path": str(tr)}


def _meta(tr, aid, **d):
    _, m = agents.agent_files(tr, aid)
    m.parent.mkdir(parents=True, exist_ok=True)
    m.write_text(json.dumps(d), encoding="utf-8")
    return m


def _launch_rec(aid, desc="D"):
    return _result("t" + aid, "x", {"isAsync": True, "status": "async_launched", "agentId": aid, "description": desc})


def test_start_stop_hooks(tmp_path):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    assert t.on_hook("s1", _start(tr, "a1", agent_type="Explore")) is True
    [r] = t.rows("s1")
    assert (r["id"], r["kind"], r["type"], r["task"], r["started"]) == ("a1", "agent", "Explore", "Explore", 1000.0)
    assert t.on_hook("s1", _start(tr, "a1")) is False  # same id is the same row
    assert len(t.rows("s1")) == 1
    assert t.has_rows()
    assert t.on_hook("s1", _stop(tr, "a1")) is True
    assert t.rows("s1") == [] and not t.has_rows()
    assert t.on_hook("s1", _stop(tr, "a1")) is False
    assert t.on_hook("s1", {"hook_event_name": "Stop"}) is False


def test_start_without_type_says_agent(tmp_path):
    t = AgentTracker(Clock())
    t.on_hook("s1", _start(tmp_path / "s.jsonl", "a1"))
    assert t.rows("s1")[0]["type"] == "agent"


def test_meta_fills_description_and_type(tmp_path):
    tr = tmp_path / "s.jsonl"
    _meta(tr, "a1", agentType="code-reviewer", description="Review auth")
    t = AgentTracker(Clock())
    t.on_hook("s1", _start(tr, "a1"))
    [r] = t.rows("s1")
    assert r["task"] == "Review auth" and r["type"] == "code-reviewer"
    # a meta file that shows up later fills the row on poll
    t.on_hook("s1", _start(tr, "a2"))
    _meta(tr, "a2", agentType="Explore", description="Look around")
    assert t.poll(set()) == {"s1"}
    assert t.rows("s1")[1]["task"] == "Look around"


def test_explicit_agent_transcript_path_used(tmp_path):
    tr = tmp_path / "s.jsonl"
    at = _agent_tr(tmp_path / "elsewhere" / "agent-a1.jsonl", "Read", file_path="/x/mod.py")
    at.with_suffix(".meta.json").write_text(json.dumps({"agentType": "Explore", "description": "Dig"}))
    t = AgentTracker(Clock())
    t.on_hook("s1", _start(tr, "a1", agent_transcript_path=str(at)))
    [r] = t.rows("s1")
    assert r["now"] == "Reading mod.py" and r["task"] == "Dig"


def test_background_command_launch_and_end(tmp_path):
    clock = Clock()
    t = AgentTracker(clock)
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    out = tmp_path / "b1.output"
    out.write_text("building\n")
    t.watch_transcript("s1", tr)
    _append(tr, [_bash_use("tb", "npm run build\nmore", description="Build it"),
                 _result("tb", f"Command running in background with ID: b1. Output is being written to: {out}. You",
                         {"backgroundTaskId": "b1"})])
    clock.t = 1005.0
    assert t.poll({"s1"}) == {"s1"}
    [r] = t.rows("s1")
    assert (r["id"], r["kind"], r["task"], r["type"], r["now"], r["started"]) == (
        "b1", "command", "Build it", "background command", "building", 1005.0)
    assert t.poll(set()) == set()  # nothing changed
    _append(tr, [_note("b1")])
    assert t.poll({"s1"}) == {"s1"}
    assert t.rows("s1") == []


def test_command_without_output_says_working(tmp_path):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    t.watch_transcript("s1", tr)
    out = tmp_path / "b1.output"
    out.write_text("")
    _append(tr, [_bash_use("tb", "sleep 9"),
                 _result("tb", f"ID: b1. Output is being written to: {out}. You", {"backgroundTaskId": "b1"})])
    t.poll({"s1"})
    assert t.rows("s1")[0]["now"] == "Working…"


def test_workflow_is_one_row(tmp_path):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    t.watch_transcript("s1", tr)
    _append(tr, [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "tw", "name": "Workflow", "input": {"description": "Big job", "script": "x"}}]}},
        _result("tw", "Workflow started", {"taskId": "w1", "outputFile": str(tmp_path / "w1.output")}),
    ])
    t.poll({"s1"})
    [r] = t.rows("s1")
    assert (r["id"], r["kind"], r["type"], r["task"]) == ("w1", "workflow", "workflow", "Big job")
    _append(tr, [_note("w1")])
    t.poll({"s1"})
    assert t.rows("s1") == []


def test_async_launch_and_hook_are_one_row(tmp_path):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    t.watch_transcript("s1", tr)
    t.on_hook("s1", _start(tr, "aaa111"))
    _append(tr, [_launch_rec("aaa111", "Implement Task 1")])
    t.poll({"s1"})
    [r] = t.rows("s1")
    assert r["id"] == "aaa111" and r["task"] == "Implement Task 1"


def test_stop_before_launch_scanned_leaves_no_zombie(tmp_path):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    t.watch_transcript("s1", tr)
    t.on_hook("s1", _start(tr, "b222"))
    t.on_hook("s1", _stop(tr, "b222"))
    _append(tr, [_launch_rec("b222")])
    t.poll({"s1"})
    assert t.rows("s1") == []


def test_launches_deduped(tmp_path):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    t.watch_transcript("s1", tr)
    _append(tr, [_launch_rec("a9"), _launch_rec("a9")])
    t.poll({"s1"})
    assert len(t.rows("s1")) == 1
    tr.write_text(json.dumps(_launch_rec("a9")) + "\n")  # replaced: scan restarts from 0 and re-emits
    t.poll({"s1"})
    assert len(t.rows("s1")) == 1


def test_watch_starts_at_end_of_existing_transcript(tmp_path):
    t = AgentTracker(Clock())
    tr = _append(tmp_path / "s.jsonl", [_launch_rec("old", "Old")])
    t.watch_transcript("s1", tr)
    t.poll({"s1"})
    assert t.rows("s1") == []
    _append(tr, [_launch_rec("new", "New")])
    t.poll({"s1"})
    assert [r["id"] for r in t.rows("s1")] == ["new"]


def test_finished_meta_removes_row(tmp_path):
    tr = tmp_path / "s.jsonl"
    m = _meta(tr, "a1", agentType="Explore", description="Look")
    t = AgentTracker(Clock())
    t.on_hook("s1", _start(tr, "a1"))
    assert len(t.rows("s1")) == 1
    m.write_text(json.dumps({"agentType": "Explore", "description": "Look", "finished": True}))
    assert t.poll(set()) == {"s1"}
    assert t.rows("s1") == []


def test_rows_survive_session_switch(tmp_path):
    t = AgentTracker(Clock())
    old = tmp_path / "old.jsonl"
    new = tmp_path / "new.jsonl"
    old.write_text("")
    new.write_text("")
    t.watch_transcript("s1", old)
    out = tmp_path / "b1.output"
    out.write_text("x\n")
    _append(old, [_bash_use("tb", "sleep 9"),
                  _result("tb", f"ID: b1. Output is being written to: {out}. You", {"backgroundTaskId": "b1"})])
    t.poll({"s1"})
    t.watch_transcript("s1", new)  # /clear
    assert len(t.rows("s1")) == 1
    _append(old, [_note("b1")])
    assert t.poll(set()) == {"s1"}  # old transcript still read though the tile is idle
    assert t.rows("s1") == []
    # the old transcript is dropped once it has no open rows
    _append(old, [_launch_rec("late")])
    t.poll({"s1"})
    assert t.rows("s1") == []


def test_now_refreshes(tmp_path):
    tr = tmp_path / "s.jsonl"
    at = _agent_tr(agents.agent_files(tr, "a1")[0], "Read", file_path="/x/one.py")
    t = AgentTracker(Clock())
    t.on_hook("s1", _start(tr, "a1"))
    assert t.rows("s1")[0]["now"] == agents.phrase("Read", {"file_path": "one.py"})
    _agent_tr(at, "Grep", pattern="needle")
    assert t.poll(set()) == {"s1"}
    assert t.rows("s1")[0]["now"] == "Searching for needle"


def test_clear(tmp_path):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    t.watch_transcript("s1", tr)
    assert t.clear("s1") is False
    t.on_hook("s1", _start(tr, "a1"))
    assert t.clear("s1") is True
    assert t.rows("s1") == [] and not t.has_rows()
    assert t.clear("s1") is False


def test_poll_reports_only_changed_sids(tmp_path):
    t = AgentTracker(Clock())
    t1, t2 = tmp_path / "1.jsonl", tmp_path / "2.jsonl"
    _agent_tr(agents.agent_files(t1, "a1")[0], "Read", file_path="/x/one.py")
    _agent_tr(agents.agent_files(t2, "a2")[0], "Read", file_path="/x/two.py")
    t.on_hook("s1", _start(t1, "a1"))
    t.on_hook("s2", _start(t2, "a2"))
    assert t.poll({"s1", "s2"}) == set()
    _agent_tr(agents.agent_files(t2, "a2")[0], "Bash", command="ls")
    assert t.poll({"s1", "s2"}) == {"s2"}


def test_poll_never_raises(tmp_path, monkeypatch):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    t.watch_transcript("s1", tr)
    t.on_hook("s1", _start(tr, "a1"))

    def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(agents, "scan_session", boom)
    monkeypatch.setattr(agents, "latest_step", boom)
    monkeypatch.setattr(agents, "read_meta", boom)
    assert t.poll({"s1"}) == set()
    assert len(t.rows("s1")) == 1


def test_hook_row_keeps_launch_source_across_session_switch(tmp_path):
    t = AgentTracker(Clock())
    old, new = tmp_path / "old.jsonl", tmp_path / "new.jsonl"
    old.write_text("")
    new.write_text("")
    t.watch_transcript("s1", old)
    t.on_hook("s1", _start(old, "a1"))
    _append(old, [_launch_rec("a1", "Task")])
    t.poll({"s1"})
    t.watch_transcript("s1", new)  # /clear
    _append(old, [_note("a1")])
    assert t.poll(set()) == {"s1"}
    assert t.rows("s1") == []


def test_switch_does_a_final_scan_of_the_old_transcript(tmp_path):
    t = AgentTracker(Clock())
    old, new = tmp_path / "old.jsonl", tmp_path / "new.jsonl"
    old.write_text("")
    new.write_text("")
    t.watch_transcript("s1", old)
    _append(old, [_launch_rec("a1", "Just before clear")])
    t.watch_transcript("s1", new)  # idle tile, never polled
    assert [r["id"] for r in t.rows("s1")] == ["a1"]
    _append(old, [_note("a1")])
    t.poll(set())
    assert t.rows("s1") == []


def test_forget_drops_the_tile(tmp_path):
    t = AgentTracker(Clock())
    t.on_hook("s1", _start(tmp_path / "s.jsonl", "a1"))
    t.forget("s1")
    assert t.rows("s1") == [] and not t.has_rows()
    t.forget("nope")


def test_done_cap_evicts_oldest(tmp_path, monkeypatch):
    monkeypatch.setattr(agents, "DONE_CAP", 3)
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    for i in range(5):
        t.on_hook("s1", _stop(tr, f"a{i}"))
    assert list(t._tiles["s1"].done) == ["a2", "a3", "a4"]
    assert t.on_hook("s1", _start(tr, "a0")) is True  # evicted ids can start again


def _queued_note(task_id):  # real shape of a notice that lands while Claude is busy (trimmed)
    note = f"<task-notification>\n<task-id>{task_id}</task-id>\n<status>completed</status>\n</task-notification>"
    return {"type": "attachment", "attachment": {"type": "queued_command", "prompt": note, "commandMode": "task-notification"}}


def _cmd_launch(tr, tmp_path, bid):
    out = tmp_path / f"{bid}.output"
    out.write_text("x\n")
    _append(tr, [_bash_use("t" + bid, "sleep 9"),
                 _result("t" + bid, f"ID: {bid}. Output is being written to: {out}. You", {"backgroundTaskId": bid})])


def test_queued_notice_and_task_stop_end_rows(tmp_path):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    t.watch_transcript("s1", tr)
    _cmd_launch(tr, tmp_path, "b1")
    _cmd_launch(tr, tmp_path, "b2")
    t.poll({"s1"})
    assert len(t.rows("s1")) == 2
    _append(tr, [_queued_note("b1"),
                 {"type": "assistant", "message": {"role": "assistant", "content": [
                     {"type": "tool_use", "id": "ts", "name": "TaskStop", "input": {"task_id": "b2"}}]}},
                 _result("ts", '{"message":"Successfully stopped task: b2 (sleep 9)","task_id":"b2"}',
                         {"message": "Successfully stopped task: b2 (sleep 9)", "task_id": "b2", "task_type": "local_bash"})])
    t.poll({"s1"})
    assert t.rows("s1") == []


def test_idle_tile_with_open_rows_still_reads_its_transcript(tmp_path):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    t.watch_transcript("s1", tr)
    _cmd_launch(tr, tmp_path, "b1")
    t.poll({"s1"})
    _append(tr, [_note("b1")])
    assert t.poll(set()) == {"s1"}  # idle, your_turn or permission: the end notice still lands
    assert t.rows("s1") == []


def _sub_meta(tr, aid, **d):  # real meta shape (agent-<id>.meta.json), trimmed
    base = {"agentType": "general-purpose", "isBuiltIn": True, "description": "Implement Task 6",
            "toolUseId": "toolu_019oR5xtnqh8YUWTJUr1m7Kc", "spawnDepth": 1, "requestShape": "sync",
            "requestNonInteractive": True, "model": "sonnet"}
    return _meta(tr, aid, **(base | d))


def test_agents_found_from_subagents_folder(tmp_path):
    clock = Clock()
    t = AgentTracker(clock)
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    _sub_meta(tr, "aold", description="Before the watch")  # an earlier process's agent: never listed
    t.watch_transcript("s1", tr)
    m = _sub_meta(tr, "a1", agentType="Explore", description="Find the parser")
    _agent_tr(agents.agent_files(tr, "a1")[0], "Read", file_path="/x/mod.py")
    _sub_meta(tr, "a2", description="Already done", finished=True)
    assert t.poll(set()) == set()  # idle with no rows: the folder isn't listed
    assert t.poll({"s1"}) == {"s1"}
    [r] = t.rows("s1")
    assert (r["id"], r["kind"], r["task"], r["type"], r["now"]) == ("a1", "agent", "Find the parser", "Explore", "Reading mod.py")
    m.write_text(json.dumps({"agentType": "Explore", "description": "Find the parser", "finished": True}))
    assert t.poll(set()) == {"s1"}
    assert t.rows("s1") == []
    t.poll({"s1"})
    assert t.rows("s1") == []  # a finished agent is not found again


def test_open_agent_rows_keep_the_folder_listed_when_idle(tmp_path):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    t.watch_transcript("s1", tr)
    _sub_meta(tr, "a1")
    t.poll({"s1"})
    _sub_meta(tr, "a2", description="Second")
    assert t.poll(set()) == {"s1"}
    assert [r["id"] for r in t.rows("s1")] == ["a1", "a2"]


def test_hook_row_without_agent_files_is_dropped_after_5s(tmp_path):
    clock = Clock()
    t = AgentTracker(clock)
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    t.watch_transcript("s1", tr)
    t.on_hook("s1", _start(tr, "ghost"))
    t.on_hook("s1", _start(tr, "real"))
    clock.t += 4.9
    t.poll(set())
    assert len(t.rows("s1")) == 2
    _sub_meta(tr, "real", description="Real one")
    clock.t += 0.2
    assert t.poll(set()) == {"s1"}
    assert [(r["id"], r["task"]) for r in t.rows("s1")] == [("real", "Real one")]


def test_clear_moves_the_read_position_to_the_end(tmp_path):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    t.watch_transcript("s1", tr)
    t.on_hook("s1", _start(tr, "a0"))
    _append(tr, [_launch_rec("pre", "Launched just before the kill")])  # Working, not scanned yet
    _sub_meta(tr, "apre", description="Agent from before the kill")
    t.clear("s1")  # restart: the old process took these with it
    t.watch_transcript("s1", tr)  # --resume keeps the transcript
    t.poll({"s1"})
    assert t.rows("s1") == []
    _append(tr, [_launch_rec("post", "After")])
    t.poll({"s1"})
    assert [r["id"] for r in t.rows("s1")] == ["post"]


# ---- poll caching: a row's files are only re-read when (mtime_ns, size) changed ----

def _tracked_agent(tmp_path, **meta):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    ap, mp = agents.agent_files(tr, "a1")
    _agent_tr(ap, "Read", file_path="one.py")
    _meta(tr, "a1", agentType="Explore", description="D", **meta)
    t.on_hook("s1", _start(tr, "a1"))
    return t, tr, ap, mp


def _count_calls(monkeypatch, name):
    calls = []
    real = getattr(agents, name)

    def wrapper(*a, **k):
        calls.append(a)
        return real(*a, **k)

    monkeypatch.setattr(agents, name, wrapper)
    return calls


def test_unchanged_files_are_not_reread(tmp_path, monkeypatch):
    t, tr, ap, mp = _tracked_agent(tmp_path)
    t.poll(set())
    steps, metas = _count_calls(monkeypatch, "latest_step"), _count_calls(monkeypatch, "read_meta")
    for _ in range(5):
        t.poll(set())
    assert steps == [] and metas == []
    assert t.rows("s1")[0]["now"] == agents.phrase("Read", {"file_path": "one.py"})


def test_appended_agent_transcript_is_picked_up(tmp_path):
    t, tr, ap, mp = _tracked_agent(tmp_path)
    t.poll(set())
    _agent_tr(ap, "Bash", command="make")
    assert t.poll(set()) == {"s1"}
    assert t.rows("s1")[0]["now"] != agents.phrase("Read", {"file_path": "one.py"})


def test_truncated_and_replaced_agent_transcript_is_picked_up(tmp_path):
    t, tr, ap, mp = _tracked_agent(tmp_path)
    t.poll(set())
    ap.write_text("", encoding="utf-8")  # truncated
    t.poll(set())
    assert t.rows("s1")[0]["now"] == "Thinking…"
    _agent_tr(ap, "Grep", pattern="x")  # replaced: different content, maybe the same size elsewhere
    t.poll(set())
    assert t.rows("s1")[0]["now"] != "Thinking…"


def test_same_size_rewrite_is_picked_up_by_mtime(tmp_path):
    import os
    t, tr, ap, mp = _tracked_agent(tmp_path)
    t.poll(set())
    old = ap.read_text(encoding="utf-8")
    new = old.replace("one.py", "two.py")
    assert len(new) == len(old)
    st = ap.stat()
    ap.write_text(new, encoding="utf-8")
    os.utime(ap, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))
    t.poll(set())
    assert t.rows("s1")[0]["now"] == agents.phrase("Read", {"file_path": "two.py"})


def test_meta_change_is_picked_up_and_finished_drops_the_row(tmp_path):
    t, tr, ap, mp = _tracked_agent(tmp_path)
    t.poll(set())
    assert t.rows("s1")[0]["task"] == "D"
    _meta(tr, "a1", agentType="Plan", description="Longer description")
    t.poll(set())
    assert (t.rows("s1")[0]["task"], t.rows("s1")[0]["type"]) == ("Longer description", "Plan")
    _meta(tr, "a1", agentType="Plan", description="Longer description", finished=True)
    t.poll(set())
    assert t.rows("s1") == []


def test_command_output_changes_are_picked_up(tmp_path):
    t = AgentTracker(Clock())
    tr = tmp_path / "s.jsonl"
    tr.write_text("")
    out = tmp_path / "b1.output"
    out.write_text("first\n")
    t.watch_transcript("s1", tr)
    _append(tr, [_bash_use("tb", "sleep 9"),
                 _result("tb", f"ID: b1. Output is being written to: {out}. You", {"backgroundTaskId": "b1"})])
    t.poll({"s1"})
    assert t.rows("s1")[0]["now"] == "first"
    out.write_text("first\nsecond\n")
    t.poll({"s1"})
    assert t.rows("s1")[0]["now"] == "second"
