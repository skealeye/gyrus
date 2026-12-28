import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from gyrus.bridge import main

PY = f'"{sys.executable}"'


def claude_home_with(tmp_path, command):
    home = tmp_path / "claude"
    home.mkdir()
    if command is not None:
        (home / "settings.json").write_text(json.dumps({"statusLine": {"type": "command", "command": command}}))
    return home


def spool_lines(home):
    return [json.loads(x) for x in (home / "spool.jsonl").read_text().splitlines()]


def run(args, stdin_text, home, claude_home):
    out = io.StringIO()
    code = main(["bridge", *args], io.StringIO(stdin_text), out, home, claude_home)
    return code, out.getvalue()


def test_hook_appends_spool_and_prints_nothing(tmp_path):
    code, out = run(["hook", "s1"], '{"hook_event_name": "Stop", "session_id": "x"}', tmp_path, claude_home_with(tmp_path, None))
    assert code == 0
    assert out == ""
    lines = spool_lines(tmp_path)
    assert len(lines) == 1
    assert lines[0]["kind"] == "hook" and lines[0]["sid"] == "s1"
    assert lines[0]["data"]["hook_event_name"] == "Stop"


def test_hook_bad_json_exits_zero(tmp_path):
    code, out = run(["hook", "s1"], "{not json", tmp_path, claude_home_with(tmp_path, None))
    assert code == 0
    assert out == ""


def test_statusline_forwards_user_command(tmp_path):
    cmd = PY + ' -c "import sys;print(\'BUDDY:\'+sys.stdin.read()[:5])"'
    code, out = run(["statusline", "s1"], '{"session_id": "abc"}', tmp_path, claude_home_with(tmp_path, cmd))
    assert code == 0
    assert out.startswith('BUDDY:{"ses')
    assert spool_lines(tmp_path)[0]["kind"] == "status"


def test_statusline_wrapper_timeout_exits_zero(tmp_path):
    cmd = PY + ' -c "import time;time.sleep(5)"'
    t0 = time.monotonic()
    code, _ = run(["statusline", "s1"], '{"session_id": "abc"}', tmp_path, claude_home_with(tmp_path, cmd))
    assert code == 0
    assert time.monotonic() - t0 < 3
    assert spool_lines(tmp_path)[0]["kind"] == "status"


def test_statusline_no_user_command_prints_nothing(tmp_path):
    code, out = run(["statusline", "s1"], '{"session_id": "abc"}', tmp_path, claude_home_with(tmp_path, None))
    assert code == 0
    assert out == ""


def test_statusline_passes_user_bytes_through_unchanged(tmp_path):
    cmd = PY + r''' -c "import sys;sys.stdout.buffer.write(b'A \xb7 B')"'''
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="utf-8")
    code = main(["bridge", "statusline", "s1"], io.StringIO("{}"), out, tmp_path, claude_home_with(tmp_path, cmd))
    out.flush()
    assert code == 0
    assert raw.getvalue() == b"A \xb7 B\n"


def test_statusline_runs_user_command_in_bash_like_claude(tmp_path):
    code, out = run(["statusline", "s1"], "{}", tmp_path, claude_home_with(tmp_path, "echo $((1+2))"))
    assert code == 0
    assert out == "3\n"


def test_parallel_appends_never_interleave(tmp_path):
    child = Path(__file__).parent / "children" / "spool_writer.py"
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).parents[2])}
    procs = [subprocess.Popen([sys.executable, str(child), str(tmp_path), f"s{i}", "25"], env=env) for i in range(8)]
    assert [p.wait(timeout=120) for p in procs] == [0] * 8
    lines = (tmp_path / "spool.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 200
    assert all(json.loads(x)["kind"] == "hook" for x in lines)


def test_main_module_exits_zero_without_appdata(tmp_path):
    env = {k: v for k, v in os.environ.items() if k.upper() != "APPDATA"}
    env["PYTHONPATH"] = str(Path(__file__).parents[2])
    proc = subprocess.run([sys.executable, "-m", "gyrus.bridge", "hook", "x"], input="{}", text=True,
                          capture_output=True, env=env, cwd=tmp_path, timeout=60)
    assert proc.returncode == 0
    assert proc.stdout == ""


def test_recorded_hook_payload_turns_into_a_status_change(tmp_path):
    # The same chain the bundle smoke test drives through gyrus-hook.exe (packaging/BUILD.md).
    from gyrus import status
    from gyrus.spool import SpoolTailer

    payload = (Path(__file__).parents[1] / "fixtures" / "hook_user_prompt_submit.json").read_text(encoding="utf-8")
    tailer = SpoolTailer(tmp_path / "spool.jsonl")
    code, out = run(["hook", "s9"], payload, tmp_path, claude_home_with(tmp_path, None))
    assert code == 0 and out == ""
    [record] = tailer.poll()
    assert record["sid"] == "s9" and record["data"]["prompt"].endswith("caf\u00e9 \u2603")
    assert status.on_hook(status.initial(0), record["data"], 1).state == "working"
