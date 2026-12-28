import json
import time
from pathlib import Path

import pytest

from gyrus.transcript import conversation

FIXTURE = Path(__file__).parent / "fixtures" / "transcript_basic.jsonl"


def test_conversation_basic_pairs():
    ex = conversation(FIXTURE)
    assert [e.question for e in ex] == ["First question?", "Second question, as parts.",
                                        "Third question, no answer yet"]
    assert ex[0].answer == "First answer."
    assert ex[1].answer == "Reading done.\n\nAll finished."
    assert ex[2].answer == ""
    assert ex[0].at == 1767261605.0  # 2026-01-01T10:00:05Z
    assert ex[2].at == 0.0  # no timestamp


def test_conversation_counts_tools():
    ex = conversation(FIXTURE)
    assert [e.tools for e in ex] == [0, 2, 0]  # sidechain tool_use not counted


def test_conversation_skips_unknown_and_bad_lines():
    texts = " ".join(e.question + e.answer for e in conversation(FIXTURE))
    assert "SIDECHAIN" not in texts and "Caveat" not in texts and "command-name" not in texts
    assert "ls output" not in texts and "file body" not in texts


def test_conversation_missing_file(tmp_path):
    assert conversation(tmp_path / "nope.jsonl") == []


def test_conversation_limit():
    assert [e.question for e in conversation(FIXTURE, limit=2)] == [
        "Second question, as parts.", "Third question, no answer yet"]


def test_conversation_caps_and_is_fast(tmp_path):
    path = tmp_path / "big.jsonl"
    big = "x" * 200_000
    with open(path, "w", encoding="utf-8") as f:
        for i in range(1000):
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": f"q{i}"}}) + "\n")
            f.write(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "text", "text": f"a{i}"}, {"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {}}]}}) + "\n")
            for j in range(3):
                body = big if (i % 40 == 0 and j == 0) else "out"
                f.write(json.dumps({"type": "user", "message": {"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": f"t{i}", "content": body}]}}) + "\n")
    assert sum(1 for _ in open(path, encoding="utf-8")) == 5000
    start = time.perf_counter()
    ex = conversation(path)
    elapsed = time.perf_counter() - start
    assert len(ex) == 50 and ex[-1].question == "q999" and ex[0].question == "q950"
    assert ex[-1].answer == "a999" and ex[-1].tools == 1
    assert elapsed < 0.3


def _reference(path):
    """Straightforward whole-file parse, independent of the backwards block reader."""
    out = []
    for line in path.read_bytes().decode("utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        msg = rec.get("message") if isinstance(rec, dict) else None
        if not isinstance(msg, dict) or rec.get("isSidechain") or rec.get("isMeta"):
            continue
        c = msg.get("content")
        if rec["type"] == "user" and isinstance(c, str):
            out.append([c.strip(), [], 0])
        elif rec["type"] == "assistant" and out:
            out[-1][1] += [p["text"].strip() for p in c if p["type"] == "text"]
            out[-1][2] += sum(1 for p in c if p["type"] == "tool_use")
    return [(q, "\n\n".join(a), n) for q, a, n in out]


def _write_mixed(path, n, newline):
    with open(path, "w", encoding="utf-8", newline="") as f:
        for i in range(n):
            recs = [{"type": "user", "message": {"role": "user", "content": f"question {i} " + "é" * (i % 7)}},
                    {"type": "assistant", "message": {"role": "assistant", "content": [
                        {"type": "text", "text": f"answer {i} " + "w" * (i * 13 % 300)},
                        {"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {}}]}},
                    {"type": "user", "message": {"role": "user", "content": [
                        {"type": "tool_result", "tool_use_id": f"t{i}", "content": "r" * (i * 31 % 500)}]}},
                    {"type": "assistant", "isSidechain": True, "message": {"role": "assistant", "content": [
                        {"type": "text", "text": "side"}]}},
                    {"type": "assistant", "message": {"role": "assistant", "content": [
                        {"type": "text", "text": f"more {i}"}]}}]
            for r in recs:
                f.write(json.dumps(r) + newline)
            if i % 17 == 0:
                f.write("garbage {" + newline)


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_conversation_block_seams_match_reference(tmp_path, monkeypatch, newline):
    import gyrus.transcript as tr
    path = tmp_path / "seams.jsonl"
    _write_mixed(path, 300, newline)
    expected = _reference(path)
    assert len(expected) == 300
    for block in (4096, 1000, 257, 64):  # many blocks; records straddle the boundaries
        monkeypatch.setattr(tr, "BLOCK", block)
        got = [(e.question, e.answer, e.tools) for e in conversation(path, limit=1000)]
        assert got == expected, block
        got = [(e.question, e.answer, e.tools) for e in conversation(path, limit=37)]
        assert got == expected[-37:], block


def test_conversation_large_window_across_blocks_is_fast(tmp_path):
    path = tmp_path / "wide.jsonl"
    big = "x" * 200_000
    with open(path, "w", encoding="utf-8") as f:
        for i in range(1000):
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": f"q{i}"}}) + "\n")
            f.write(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "text", "text": f"a{i}"}, {"type": "tool_use", "id": "t", "name": "Bash", "input": {}}]}}) + "\n")
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t", "content": big if i % 40 == 0 else "out"}]}}) + "\n")
    assert path.stat().st_size > 3 * (1 << 20)
    start = time.perf_counter()
    ex = conversation(path, limit=1000)
    elapsed = time.perf_counter() - start
    assert len(ex) == 1000 and ex[0].question == "q0" and ex[-1].answer == "a999"
    assert elapsed < 0.3


def test_conversation_odd_timestamp_does_not_blank_everything(tmp_path):
    lines = [{"type": "user", "timestamp": ts, "message": {"role": "user", "content": f"q{i}"}}
             for i, ts in enumerate(["2026-01-01T10:00:00Z", "9999-12-31T23:59:59", "garbage",
                                     "0001-01-01T00:00:00", 12345, "2026-01-01T10:00:09Z"])]
    path = tmp_path / "odd.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in lines) + "\n", encoding="utf-8")
    ex = conversation(path)
    assert [e.question for e in ex] == ["q0", "q1", "q2", "q3", "q4", "q5"]
    assert [e.at == 0.0 for e in ex] == [False, True, True, True, True, False]


def test_conversation_bad_path_returns_empty():
    assert conversation(Path("bad\0name.jsonl")) == []


# ---- Plan 6: last text block, summary, history ----

from gyrus.transcript import history, summary


def _write(path, recs):
    path.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")


def _q(text, ts=None):
    r = {"type": "user", "message": {"role": "user", "content": text}}
    if ts:
        r["timestamp"] = ts
    return r


def _a(*parts):
    return {"type": "assistant", "message": {"role": "assistant", "content": list(parts)}}


def _text(t):
    return {"type": "text", "text": t}


def _tool(i="t"):
    return {"type": "tool_use", "id": i, "name": "Bash", "input": {}}


def _result(i="t"):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": i, "content": "out"}]}}


def test_last_is_the_final_text_block_not_the_joined_turn(tmp_path):
    p = tmp_path / "t.jsonl"
    _write(p, [_q("q"), _a(_text("one"), _tool()), _result(), _a(_text("two"), _text("  three  "))])
    ex = conversation(p)
    assert ex[0].answer == "one\n\ntwo\n\nthree"
    assert ex[0].last == "three"


def test_last_skips_a_trailing_tool_call(tmp_path):
    p = tmp_path / "t.jsonl"
    _write(p, [_q("q"), _a(_text("before tools")), _a(_tool()), _result(), _a(_text("   "), _tool("u")), _result("u")])
    ex = conversation(p)
    assert ex[0].last == "before tools" and ex[0].tools == 2


def test_last_on_fixture():
    ex = conversation(FIXTURE)
    assert [e.last for e in ex] == ["First answer.", "All finished.", ""]


def test_summary_of_latest_exchange(tmp_path):
    p = tmp_path / "t.jsonl"
    _write(p, [_q("old", "2026-01-01T10:00:00Z"), _a(_text("old answer")),
               _q("new question", "2026-01-01T10:00:09Z"), _a(_text("part one")), _a(_text("Done?"), _tool())])
    assert summary(p) == {"question": "new question", "answer": "Done?", "at": 1767261609.0, "count": 2}


def test_summary_skips_slash_commands(tmp_path):
    p = tmp_path / "t.jsonl"
    _write(p, [_q("real question"), _a(_text("real answer")),
               _q("<command-name>/model</command-name>"), _q("<local-command-stdout>Set model</local-command-stdout>")])
    s = summary(p)
    assert s["question"] == "real question" and s["answer"] == "real answer" and s["count"] == 1


def test_summary_missing_or_empty_file(tmp_path):
    assert summary(tmp_path / "nope.jsonl") is None
    assert summary(Path("bad\0name.jsonl")) is None
    p = tmp_path / "empty.jsonl"
    p.write_text("", encoding="utf-8")
    assert summary(p) is None


def test_summary_question_without_answer(tmp_path):
    p = tmp_path / "t.jsonl"
    _write(p, [_q("waiting")])
    assert summary(p) == {"question": "waiting", "answer": "", "at": 0.0, "count": 1}


def test_summary_count_caps_at_200_and_history_is_200(tmp_path):
    p = tmp_path / "t.jsonl"
    recs = []
    for i in range(260):
        recs += [_q(f"q{i}"), _a(_text(f"a{i}"))]
    _write(p, recs)
    s = summary(p)
    assert s["count"] == 200 and s["question"] == "q259" and s["answer"] == "a259"
    h = history(p)
    assert len(h) == 200 and h[0].question == "q60" and h[-1].last == "a259"
    assert len(conversation(p)) == 50


# ---- Final review: prompt-type slash commands and skills are questions; local commands aren't ----

def _skill(name, args=""):
    """A skill / prompt command as Claude Code records it: the command, then its isMeta expansion."""
    body = f"<command-message>{name.lstrip('/')}</command-message>\n<command-name>{name}</command-name>"
    if args:
        body += f"\n<command-args>{args}</command-args>"
    return [_q(body), {"type": "user", "isMeta": True, "message": {"role": "user", "content": [
        _text(f"Base directory for this skill: x\n\n# {name}\n\nSkill body")]}}]


def _local(name, out="done", system=False):
    """A local command (/model, /clear): no assistant turn, just its stdout."""
    cmd = _q(f"<command-name>{name}</command-name>\n            <command-message>{name[1:]}</command-message>\n"
             "            <command-args></command-args>")
    stdout = f"<local-command-stdout>{out}</local-command-stdout>"
    if system:
        return [cmd, {"type": "system", "subtype": "local_command", "content": stdout}]
    return [cmd, _q(stdout)]


def test_skill_command_gets_its_own_exchange(tmp_path):
    p = tmp_path / "t.jsonl"
    _write(p, [_q("real question"), _a(_text("real answer")),
               *_skill("/caveman", "status"), _a(_text("caveman on")),
               *_skill("/superpowers:brainstorming"), _a(_text("let's brainstorm"), _tool())])
    ex = conversation(p)
    assert [(e.question, e.answer, e.tools) for e in ex] == [
        ("real question", "real answer", 0), ("/caveman status", "caveman on", 0),
        ("/superpowers:brainstorming", "let's brainstorm", 1)]
    s = summary(p)
    assert s["question"] == "/superpowers:brainstorming" and s["answer"] == "let's brainstorm" and s["count"] == 3


def test_skill_command_awaiting_its_reply_is_the_latest_question(tmp_path):
    p = tmp_path / "t.jsonl"
    _write(p, [_q("real question"), _a(_text("real answer")), *_skill("/caveman", "status")])
    assert summary(p) == {"question": "/caveman status", "answer": "", "at": 0.0, "count": 2}


def test_local_command_makes_no_empty_exchange(tmp_path):
    p = tmp_path / "t.jsonl"
    _write(p, [_q("q1"), _a(_text("a1")), *_local("/model"), *_local("/clear", "", system=True),
               _q("<command-name>/help</command-name>"),  # no stdout recorded at all
               _q("q2"), _a(_text("a2")), *_local("/model", "Set model")])
    assert [(e.question, e.answer) for e in conversation(p)] == [("q1", "a1"), ("q2", "a2")]
    s = summary(p)
    assert s["question"] == "q2" and s["answer"] == "a2" and s["count"] == 2


# ---- summary cache and incremental reads (v1.0.11) ----

import os
import random

import gyrus.transcript as tr


def _ref_summary(path):
    """The uncached summary: every exchange read back from the end, up to the cap."""
    latest, count = None, 0
    for ex in tr._exchanges_newest_first(path):
        if latest is None:
            latest = {"question": ex.question, "answer": ex.last, "at": ex.at}
        count += 1
        if count >= tr.HISTORY_LIMIT:
            break
    return None if latest is None else {**latest, "count": count}


def _random_records(rnd, i):
    kind = rnd.choice(["plain", "plain", "plain", "skill", "local", "local_system", "bare_command", "tools", "side"])
    if kind == "plain":
        return [_q(f"q{i}"), _a(_text(f"a{i}"))]
    if kind == "skill":
        return [*_skill("/caveman", f"x{i}"), _a(_text(f"skill answer {i}"))]
    if kind == "local":
        return _local("/model", f"set {i}")
    if kind == "local_system":
        return _local("/clear", "", system=True)
    if kind == "bare_command":
        return [_q("<command-name>/help</command-name>")]
    if kind == "tools":
        return [_q(f"q{i}"), _a(_text("working"), _tool()), _result(), _a(_text(f"done {i}"))]
    return [_q(f"q{i}"), {"type": "assistant", "isSidechain": True, "message": {"role": "assistant", "content": [_text("s")]}}]


@pytest.mark.parametrize("limit", [200, 4, 1])
def test_summary_matches_the_uncached_reference_through_random_appends(tmp_path, monkeypatch, limit):
    monkeypatch.setattr(tr, "HISTORY_LIMIT", limit)
    for seed in range(8):
        rnd = random.Random(seed)
        p = tmp_path / f"r{limit}-{seed}.jsonl"
        p.write_text("", encoding="utf-8")
        for i in range(60):
            with open(p, "a", encoding="utf-8") as f:
                for r in _random_records(rnd, i):
                    f.write(json.dumps(r) + "\n")
                if rnd.random() < 0.1:
                    f.write('{"type": "user", "message": {"content": "part')  # a half-written last line
                    f.flush()
                    assert summary(p) == _ref_summary(p)
                    f.write('ial"}}\n')
            if rnd.random() < 0.7:  # the hub doesn't read after every append
                assert summary(p) == _ref_summary(p), (limit, seed, i)
        assert summary(p) == _ref_summary(p)


def test_summary_is_cached_until_the_file_changes(tmp_path, monkeypatch):
    p = tmp_path / "c.jsonl"
    _write(p, [_q("q1"), _a(_text("a1"))])
    first = summary(p)
    calls = []
    real = tr._lines_at_reversed
    monkeypatch.setattr(tr, "_lines_at_reversed", lambda *a, **k: calls.append(a) or real(*a, **k))
    for _ in range(3):
        assert summary(p) == first
    assert calls == []
    first["count"] = 99  # callers get copies
    assert summary(p)["count"] == 1


def test_summary_of_a_grown_file_reads_from_the_newest_question_only(tmp_path, monkeypatch):
    p = tmp_path / "g.jsonl"
    recs = []
    for i in range(300):
        recs += [_q(f"q{i}"), _a(_text(f"a{i}"), _tool()), _result()]
    _write(p, recs)
    assert summary(p)["count"] == 200
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(_q("new")) + "\n")
    floors = []
    real = tr._lines_at_reversed
    monkeypatch.setattr(tr, "_lines_at_reversed", lambda path, floor=0: floors.append(floor) or real(path, floor))
    s = summary(p)
    assert s["question"] == "new" and s["count"] == 200 and s["answer"] == ""
    assert floors and floors[0] > 0  # not read back to the cap
    assert s == _ref_summary(p)


def test_summary_notices_truncated_replaced_and_deleted_files(tmp_path):
    p = tmp_path / "t.jsonl"
    _write(p, [_q("q1"), _a(_text("a1")), _q("q2"), _a(_text("a2"))])
    assert summary(p)["question"] == "q2"
    _write(p, [_q("q1"), _a(_text("a1"))])  # truncated
    assert summary(p) == _ref_summary(p) and summary(p)["question"] == "q1"
    _write(p, [_q("other"), _a(_text("a longer, different answer")), _q("more"), _a(_text("x")), _q("again")])  # replaced, larger
    assert summary(p) == _ref_summary(p) and summary(p)["question"] == "again" and summary(p)["count"] == 3
    st = p.stat()
    p.write_text(p.read_text(encoding="utf-8").replace("again", "agaiN"), encoding="utf-8")  # same size, later mtime
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))
    assert summary(p)["question"] == "agaiN"
    p.unlink()
    assert summary(p) is None


def test_summary_of_a_pending_local_command_follows_its_output(tmp_path):
    p = tmp_path / "l.jsonl"
    _write(p, [_q("q1"), _a(_text("a1")), _q("<command-name>/model</command-name>")])
    assert summary(p)["question"] == "/model" and summary(p)["count"] == 2
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(_q("<local-command-stdout>Set</local-command-stdout>")) + "\n")
    assert summary(p) == _ref_summary(p) and summary(p)["question"] == "q1" and summary(p)["count"] == 1


def test_summary_cache_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(tr, "SUMMARY_CACHE_LIMIT", 3)
    for i in range(6):
        p = tmp_path / f"b{i}.jsonl"
        _write(p, [_q(f"q{i}")])
        summary(p)
    assert len(tr._summaries) <= 3


def test_reading_back_starts_small_and_grows(tmp_path, monkeypatch):
    p = tmp_path / "s.jsonl"
    _write(p, [_q("q1"), _a(_text("a1"))])
    monkeypatch.setattr(tr, "START_BLOCK", 100)
    monkeypatch.setattr(tr, "BLOCK", 800)
    with open(p, "a", encoding="utf-8") as f:
        for i in range(100):
            f.write(json.dumps(_result()) + "\n")
    lines = list(tr._lines_at_reversed(p))
    assert len(lines) == 102
    offsets = [o for o, _ in lines]
    assert offsets == sorted(offsets, reverse=True)
    raw = p.read_bytes()
    assert all(raw[o:o + len(l)] == l for o, l in lines)  # offsets point at the lines
