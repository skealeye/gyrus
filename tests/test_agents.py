import json
from pathlib import Path

from gyrus import agents


def _w(path: Path, recs, raw: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in recs) + raw, encoding="utf-8")
    return path


def _asst(*blocks):
    return {"type": "assistant", "isSidechain": True, "agentId": "a1", "message": {"role": "assistant", "content": list(blocks)}}


def _use(name, **inp):
    return {"type": "tool_use", "id": "t", "name": name, "input": inp}


def test_phrase_each_tool():
    p = agents.phrase
    assert p("Read", {"file_path": r"C:\Users\x\proj\mod.py"}) == "Reading mod.py"
    for t in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        assert p(t, {"file_path": "/x/y.py"}) == "Editing y.py"
    assert p("Bash", {"command": "pytest -q\nsecond"}) == "Running pytest -q"
    assert p("PowerShell", {"command": "ls"}) == "Running ls"
    assert p("Grep", {"pattern": "foo"}) == "Searching for foo"
    assert p("Glob", {"pattern": "*.py"}) == "Searching for *.py"
    assert p("WebSearch", {"query": "cats"}) == "Searching the web for cats"
    assert p("WebFetch", {"url": "https://example.com/a/b"}) == "Reading example.com"
    assert p("Agent", {"description": "Review it"}) == "Starting an agent: Review it"
    assert p("Task", {"description": "Do"}) == "Starting an agent: Do"


def test_phrase_unknown_tool_uses_name():
    assert agents.phrase("Frobnicate", {"x": 1}) == "Frobnicate"
    assert agents.phrase("Read", {}) == "Read"


def test_read_meta_finished(tmp_path):
    m = tmp_path / "agent-a1.meta.json"
    m.write_text(json.dumps({"agentType": "Explore", "description": "Look", "finished": True}))
    assert agents.read_meta(m) == {"type": "Explore", "description": "Look", "finished": True}
    m.write_text(json.dumps({"agentType": "x", "description": "d"}))
    assert agents.read_meta(m)["finished"] is False
    assert agents.read_meta(tmp_path / "none.json") is None
    m.write_text("{bad")
    assert agents.read_meta(m) is None


def test_latest_step_last_tool_use(tmp_path):
    f = _w(tmp_path / "agent-a1.jsonl", [
        {"type": "api-request"},
        _asst(_use("Read", file_path="/a/one.py")),
        {"type": "user", "isSidechain": True, "message": {"role": "user", "content": []}},
        _asst({"type": "text", "text": "ok"}, _use("Grep", pattern="needle")),
        {"type": "api-request"},
    ])
    assert agents.latest_step(f) == "Searching for needle"


def test_latest_step_thinking(tmp_path):
    f = _w(tmp_path / "a.jsonl", [_asst(_use("Read", file_path="x")), _asst({"type": "text", "text": "done"})])
    assert agents.latest_step(f) == "Thinking…"
    g = _w(tmp_path / "b.jsonl", [{"type": "api-request"}])
    assert agents.latest_step(g) == "Thinking…"


def test_latest_step_malformed_is_working(tmp_path):
    assert agents.latest_step(tmp_path / "missing.jsonl") == "Working…"
    f = tmp_path / "a.jsonl"
    f.write_text("{not json\n")
    assert agents.latest_step(f) == "Working…"
    f.write_bytes(b"\xff\xfe\x00bad\n")
    assert agents.latest_step(f) == "Working…"


def _result(tool_use_id, text, tur):
    return {"type": "user", "timestamp": "2026-10-29T10:00:00.000Z",
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_use_id, "content": text}]},
            "toolUseResult": tur}


def _session(tmp_path):
    return _w(tmp_path / "s.jsonl", [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            _use("Bash", command="npm run dev\nmore", description="Dev server") | {"id": "tb"},
            _use("Bash", command="sleep 5 && echo hi\nmore") | {"id": "tc"},
            _use("Workflow", description="Big job", script="x") | {"id": "tw"},
        ]}},
        _result("ta", "Async agent launched", {"isAsync": True, "status": "async_launched", "agentId": "aaa111",
                                              "description": "Implement Task 1"}),
        _result("tb", "Command running in background with ID: b1. Output is being written to: C:\\Users\\x\\tasks\\b1.output. You",
                {"stdout": "", "backgroundTaskId": "b1"}),
        _result("tc", "Command running in background with ID: b2. Output is being written to: C:\\Users\\x\\tasks\\b2.output. You",
                {"backgroundTaskId": "b2"}),
        _result("tw", "Workflow started", {"taskId": "w1", "outputFile": "C:\\Users\\x\\tasks\\w1.output"}),
    ])


def test_scan_finds_agent_command_workflow_launches(tmp_path):
    f = _session(tmp_path)
    launches, ended, off = agents.scan_session(f, 0)
    by = {x["id"]: x for x in launches}
    assert by["aaa111"]["kind"] == "agent" and by["aaa111"]["task"] == "Implement Task 1"
    assert by["aaa111"]["output"] is None
    assert by["b1"]["kind"] == "command" and by["b1"]["task"] == "Dev server"
    assert by["b1"]["output"] == "C:\\Users\\x\\tasks\\b1.output"
    assert by["b2"]["task"] == "sleep 5 && echo hi"
    assert by["w1"]["kind"] == "workflow" and by["w1"]["task"] == "Big job"
    assert by["w1"]["output"] == "C:\\Users\\x\\tasks\\w1.output"
    assert by["b1"]["at"] > 0
    assert ended == [] and off == f.stat().st_size


def test_scan_finds_notifications(tmp_path):
    note = ("<task-notification>\n<task-id>b1</task-id>\n<tool-use-id>tb</tool-use-id>\n"
            "<status>failed</status>\n<summary>x</summary>\n</task-notification>")
    note2 = note.replace("b1", "aaa111").replace("failed", "completed")
    f = _w(tmp_path / "s.jsonl", [
        {"type": "user", "message": {"role": "user", "content": note}},
        {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": note2}]}},
        {"type": "user", "message": {"role": "user", "content": "plain"}},
    ])
    launches, ended, _ = agents.scan_session(f, 0)
    assert launches == [] and ended == ["b1", "aaa111"]


def test_scan_reads_from_offset(tmp_path):
    f = _w(tmp_path / "s.jsonl", [_result("ta", "x", {"isAsync": True, "status": "async_launched", "agentId": "one", "description": "d"})])
    _, _, off = agents.scan_session(f, 0)
    line = json.dumps(_result("tb", "x", {"isAsync": True, "status": "async_launched", "agentId": "two", "description": "e"})) + "\n"
    with open(f, "ab") as fh:
        fh.write(line[:40].encode())  # half-written
    launches, _, off2 = agents.scan_session(f, off)
    assert launches == [] and off2 == off
    with open(f, "ab") as fh:
        fh.write(line[40:].encode())
    launches, _, off3 = agents.scan_session(f, off2)
    assert [x["id"] for x in launches] == ["two"] and off3 == f.stat().st_size


def test_last_output_line_strips_ansi(tmp_path):
    f = tmp_path / "b1.output"
    f.write_bytes(b"first\n\x1b[32mgreen ok\x1b[0m\n\n  \n")
    assert agents.last_output_line(f) == "green ok"
    assert agents.last_output_line(tmp_path / "none") == ""
    f.write_bytes(b"")
    assert agents.last_output_line(f) == ""


def test_agent_files(tmp_path):
    t = tmp_path / "proj" / "sess-1.jsonl"
    j, m = agents.agent_files(t, "abc")
    assert j == tmp_path / "proj" / "sess-1" / "subagents" / "agent-abc.jsonl"
    assert m == tmp_path / "proj" / "sess-1" / "subagents" / "agent-abc.meta.json"


def test_scan_pairs_tool_use_across_polls(tmp_path):
    f = _w(tmp_path / "s.jsonl", [{"type": "assistant", "message": {"role": "assistant", "content": [
        _use("Bash", command="make all\nmore") | {"id": "tc"}, _use("Workflow", description="Big job") | {"id": "tw"}]}}])
    pending = {}
    launches, _, off = agents.scan_session(f, 0, pending)
    assert launches == [] and set(pending) == {"tc", "tw"}
    with open(f, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(_result("tc", "Command running in background with ID: b2. Output is being written to: C:\\o\\b2.output. x",
                                    {"backgroundTaskId": "b2"})) + "\n")
        fh.write(json.dumps(_result("tw", "started", {"taskId": "w1"})) + "\n")
    launches, _, _ = agents.scan_session(f, off, pending)
    by = {x["id"]: x for x in launches}
    assert by["b2"]["task"] == "make all" and by["w1"]["task"] == "Big job"
    assert pending == {}


def test_scan_pending_is_capped(tmp_path):
    f = _w(tmp_path / "s.jsonl", [{"type": "assistant", "message": {"role": "assistant", "content": [
        _use("Bash", command="x") | {"id": f"t{i}"} for i in range(agents.PENDING_CAP + 20)]}}])
    pending = {}
    agents.scan_session(f, 0, pending)
    assert len(pending) == agents.PENDING_CAP and "t219" in pending and "t0" not in pending


def test_scan_restarts_when_file_shrinks(tmp_path):
    f = _w(tmp_path / "s.jsonl", [_result("ta", "x", {"isAsync": True, "status": "async_launched", "agentId": "one", "description": "d"})])
    launches, _, off = agents.scan_session(f, 10**9)
    assert [x["id"] for x in launches] == ["one"] and off == f.stat().st_size


def test_last_output_line_carriage_return(tmp_path):
    f = tmp_path / "o.output"
    f.write_bytes(b"start\n10%\r50%\r100%\r\n")
    assert agents.last_output_line(f) == "100%"


# Real line shapes (trimmed, personal content stripped) for the end notices that are not user messages.
_REAL_NOTE = ("<task-notification>\n<task-id>{tid}</task-id>\n<tool-use-id>toolu_01HeLC9ENCEVkXmAfwGU1K4C</tool-use-id>\n"
              "<output-file>C:\\Users\\u\\AppData\\Local\\Temp\\claude\\D--Git\\s1\\tasks\\{tid}.output</output-file>\n"
              "<status>completed</status>\n<summary>Background command \"python run.py\" completed (exit code 0)</summary>\n"
              "</task-notification>")


def _queue_op(tid, op="enqueue"):
    return {"type": "queue-operation", "operation": op, "timestamp": "2026-09-25T04:39:00.647Z", "sessionId": "s1",
            "content": _REAL_NOTE.format(tid=tid)}


def _queued_command(tid):
    return {"parentUuid": "p", "isSidechain": False, "type": "attachment", "uuid": "u", "timestamp": "2026-09-25T04:39:00.647Z",
            "attachment": {"type": "queued_command", "prompt": _REAL_NOTE.format(tid=tid), "commandMode": "task-notification",
                           "timestamp": "2026-09-25T04:39:00.647Z"},
            "rendered": [{"content": "<system-reminder>\n[SYSTEM NOTIFICATION - NOT USER INPUT]\n" + _REAL_NOTE.format(tid=tid)}],
            "renderedRole": "system"}


def _task_stop_use(use_id, tid):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": use_id, "name": "TaskStop", "input": {"task_id": tid}, "caller": {"type": "direct"}}]}}


def _task_stop_result(use_id, tid, tur=True):
    msg = f"Successfully stopped task: {tid} (.venv/Scripts/python -m http.server 8765)"
    body = json.dumps({"message": msg, "task_id": tid, "task_type": "local_bash", "command": ".venv/Scripts/python -m http.server 8765"})
    rec = {"type": "user", "timestamp": "2026-10-15T01:17:57.022Z",
           "message": {"role": "user", "content": [{"tool_use_id": use_id, "type": "tool_result", "content": body}]}}
    if tur:
        rec["toolUseResult"] = {"message": msg, "task_id": tid, "task_type": "local_bash",
                                "command": ".venv/Scripts/python -m http.server 8765"}
    return rec


def test_scan_reads_notices_queued_while_busy(tmp_path):
    f = _w(tmp_path / "s.jsonl", [_queue_op("bq1"), _queued_command("bq1"), _queued_command("bq2"), _queue_op("bq3"),
                                  _queue_op("bq4", "remove"), {"type": "queue-operation", "operation": "enqueue", "content": "hi"}])
    launches, ended, _ = agents.scan_session(f, 0)
    assert launches == [] and set(ended) >= {"bq1", "bq2", "bq3"} and len(ended) == len(set(ended))


def test_scan_reads_task_stop_as_an_end(tmp_path):
    f = _w(tmp_path / "s.jsonl", [
        _task_stop_use("toolu_1", "bs1"), _task_stop_result("toolu_1", "bs1"),
        _task_stop_use("toolu_2", "bs2"), _task_stop_result("toolu_2", "bs2", tur=False),  # older shape: no toolUseResult
        _task_stop_use("toolu_3", "bs3"),
        {"type": "user", "message": {"role": "user", "content": [{"tool_use_id": "toolu_3", "type": "tool_result",
         "content": "<tool_use_error>Task bs3 is not running (status: completed)</tool_use_error>", "is_error": True}]},
         "toolUseResult": "Error: Task bs3 is not running (status: completed)"},
        _task_stop_result("toolu_unpaired", "bs4"),  # its tool_use was before the scan offset
    ])
    _, ended, _ = agents.scan_session(f, 0)
    assert set(ended) == {"bs1", "bs2", "bs3", "bs4"}


def test_latest_step_parses_only_assistant_lines(tmp_path, monkeypatch):
    big = {"type": "user", "isSidechain": True, "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t", "content": "x" * 100}]}}
    f = _w(tmp_path / "a.jsonl", [_asst(_use("Read", file_path="/a/one.py"))] + [big] * 5)
    calls = []
    real = json.loads
    monkeypatch.setattr(agents.json, "loads", lambda s, *a, **k: calls.append(1) or real(s, *a, **k))
    assert agents.latest_step(f) == "Reading one.py"
    assert len(calls) == 1


def test_read_meta_stopped_by_user_is_finished(tmp_path):
    m = tmp_path / "agent-a1.meta.json"  # real shape: a stopped agent's meta can lack "finished"
    m.write_text(json.dumps({"agentType": "general-purpose", "description": "d", "requestShape": "background",
                             "stoppedByUser": True}))
    assert agents.read_meta(m)["finished"] is True


def _agent_on_disk(session: Path, aid: str, finished: bool, age: float = 0.0) -> None:
    import json, os, time
    folder = session.parent / session.stem / "subagents"
    folder.mkdir(parents=True, exist_ok=True)
    meta, log = folder / f"agent-{aid}.meta.json", folder / f"agent-{aid}.jsonl"
    meta.write_text(json.dumps({"agentType": "Explore", "description": f"job {aid}", "finished": finished}), encoding="utf-8")
    log.write_text("{}\n", encoding="utf-8")
    t = time.time() - age
    os.utime(meta, (t, t))
    os.utime(log, (t, t))


def test_a_conversation_brought_in_from_outside_lists_its_running_agents(tmp_path):
    session = tmp_path / "proj" / "sess-1.jsonl"
    session.parent.mkdir()
    session.write_text("", encoding="utf-8")
    _agent_on_disk(session, "run", finished=False)             # running in the old process
    _agent_on_disk(session, "done", finished=True)             # finished
    _agent_on_disk(session, "old", finished=False, age=3600)   # unfinished but long dead
    outside, own = agents.AgentTracker(), agents.AgentTracker()
    outside.watch_transcript("t", session, outside=True)
    own.watch_transcript("t", session)
    assert [r["task"] for r in outside.rows("t")] == ["job run"]
    assert own.rows("t") == []  # one Gyrus ran itself: its old agents died with the process
