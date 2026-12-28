import pytest

from gyrus.controls import ControlQueue, Draft, keys_for


def test_keys_for_each_control():
    # the model is picked in /model's picker ("s" = this session only); /model <arg> would save a default
    assert keys_for("model", "Fable 5.1") == "/model\r"
    assert keys_for("model", "Default (recommended)") == "/model\r"
    assert keys_for("effort", "xhigh") == "/model\r"  # set in the picker with ←/→, then "s": /effort saves a default
    assert keys_for("remote", "on") == "/remote-control\r"
    assert keys_for("remote", "off") == "/remote-control\r"
    assert keys_for("verbose", "on") == ""  # no keys: the hub restarts the session with or without --verbose
    assert keys_for("cancel", None) == "\x1b"


@pytest.mark.parametrize("kind,value", [("nope", "x"), ("model", "gpt"), ("model", "opus"), ("model", None), ("effort", "ultra"),
                                        ("remote", "maybe"), ("verbose", "1"), ("cancel", "x")])
def test_keys_for_rejects_unknown(kind, value):
    with pytest.raises(ValueError):
        keys_for(kind, value)


def test_draft_printable_then_enter():
    d = Draft()
    assert d.empty
    d.feed("h")
    assert not d.empty
    d.feed("i")
    d.feed("\x7f")  # backspace is not counted
    assert not d.empty
    d.feed("\r")
    assert d.empty


def test_draft_lone_esc_keeps_draft_ctrl_c_clears():
    d = Draft()
    d.feed("abc")
    d.feed("\x1b")  # one Esc doesn't clear Claude Code's prompt text
    assert not d.empty
    d.feed("\x1b")
    assert not d.empty
    d.feed("\x03")
    assert d.empty
    d.feed("abc")
    d.feed("\r")
    assert d.empty


def test_draft_arrow_keys_do_not_dirty():
    d = Draft()
    for k in ("\x1b[A", "\x1b[B", "\x1b[I", "\x1b[O"):
        d.feed(k)
    assert d.empty
    d.feed("x")
    d.feed("\x1b[A")
    assert not d.empty
    d.feed("\x1b[200~pasted\x1b[201~")
    assert not d.empty


def test_queue_waits_while_working():
    q = ControlQueue()
    q.request("model", "Opus 5.5")
    for state in ("starting", "working", "permission"):
        assert q.ready(state, True) == []
    assert q.pending() == {"model": "Opus 5.5"}
    assert q.ready("idle", True) == ["/model\r"]
    assert q.pending() == {}
    assert q.ready("idle", True) == []


def test_queue_waits_for_empty_draft():
    q = ControlQueue()
    q.request("effort", "high")
    assert q.ready("idle", False) == []
    assert q.ready("your_turn", True) == ["/model\r"]


def test_queue_latest_value_wins():
    q = ControlQueue()
    q.request("model", "Opus 5.5")
    q.request("model", "Haiku 4.5")
    assert q.pending() == {"model": "Haiku 4.5"}
    assert q.ready("idle", True) == ["/model\r"]


def test_cancel_bypasses_queue_verbose_waits_like_a_command():
    q = ControlQueue()
    q.request("verbose", "on")
    q.request("cancel", None)
    q.request("model", "Opus 5.5")
    assert q.pending() == {"verbose": "on", "model": "Opus 5.5"}
    assert q.ready("working", False) == ["\x1b"]
    assert q.pending() == {"verbose": "on", "model": "Opus 5.5"}


def test_draft_backslash_enter_keeps_draft():
    d = Draft()
    d.feed("abc\\")
    d.feed("\r")
    assert not d.empty and not d.submitted
    d.feed("def")
    d.feed("\r")
    assert d.empty and d.submitted


def test_draft_enter_on_empty_is_not_a_submit():
    d = Draft()
    d.feed("\r")
    assert d.empty and not d.submitted


def test_queue_sends_one_slash_command_per_ready():
    q = ControlQueue()
    q.request("model", "Opus 5.5")
    q.request("effort", "high")
    q.request("verbose", "on")
    assert q.ready("idle", True) == ["/model\r"]
    assert q.pending() == {"effort": "high", "verbose": "on"}
    assert q.ready("idle", True) == ["/model\r"]
    assert q.ready_items("idle", True) == [("verbose", "on", "")]


def test_queue_rejects_bad_request():
    q = ControlQueue()
    with pytest.raises(ValueError):
        q.request("model", "gpt")
    assert q.pending() == {}


def test_draft_remembers_the_submitted_line():
    d = Draft()
    d.feed("/remote-con")
    d.feed("trol")
    d.feed("\r")
    assert d.submitted and d.last_line == "/remote-control"
    d.feed("ab\x7fc\r")  # backspace takes a character off the line
    assert d.last_line == "ac"
    d.feed("x\x03")
    assert d.line == ""


def test_is_remote_command():
    from gyrus.controls import is_remote_command
    for line in ("/remote-control", " /remote-control ", "/remote", "/rem", "/rc"):
        assert is_remote_command(line), line
    for line in ("/re", "/review", "remote-control", "/remote-control-x", "/model"):
        assert not is_remote_command(line), line


def test_draft_clear():
    d = Draft()
    d.feed("abc")
    d.clear()
    assert d.empty and d.line == ""
    d.feed("\r")
    assert not d.submitted and d.last_line == ""
