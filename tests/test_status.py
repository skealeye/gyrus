import pytest

from gyrus import status as st
from gyrus.status import Status, initial, on_hook, on_input, on_focus, dismiss, on_exit


def hook(name, **kw):
    return {"hook_event_name": name, **kw}


def test_initial_is_starting():
    s = initial(10.0)
    assert (s.state, s.since, s.message, s.ended) == ("starting", 10.0, "", False)


def test_session_start_goes_idle():
    s = on_hook(initial(1), hook("SessionStart"), 2)
    assert (s.state, s.since) == ("idle", 2)


def test_user_prompt_submit_goes_working():
    assert on_hook(initial(1), hook("UserPromptSubmit"), 2).state == "working"


def test_stop_goes_your_turn_with_message():
    s = on_hook(initial(1), hook("Stop", last_assistant_message="done"), 2)
    assert (s.state, s.message) == ("your_turn", "done")


def test_stop_message_trimmed_to_300():
    s = on_hook(initial(1), hook("Stop", last_assistant_message="x" * 500), 2)
    assert len(s.message) == 300


def test_message_kept_when_transition_has_none():
    s = on_hook(initial(1), hook("Stop", last_assistant_message="hi"), 2)
    s = on_hook(s, hook("UserPromptSubmit"), 3)
    assert (s.state, s.message) == ("working", "hi")


def test_permission_prompt_notification():
    s = on_hook(initial(1), hook("Notification", notification_type="permission_prompt", message="Allow?"), 2)
    assert (s.state, s.message) == ("permission", "Allow?")


def test_idle_prompt_notification_is_your_turn():
    s = on_hook(initial(1), hook("Notification", notification_type="idle_prompt"), 2)
    assert s.state == "your_turn"


def test_agent_needs_input_notification_is_your_turn():
    s = on_hook(initial(1), hook("Notification", notification_type="agent_needs_input"), 2)
    assert s.state == "your_turn"


def test_other_notification_unchanged():
    s0 = initial(1)
    assert on_hook(s0, hook("Notification", notification_type="auth_success"), 2) == s0


def test_session_end_does_not_end_the_tile():
    # /resume and /clear fire SessionEnd for the old conversation while the process lives on;
    # only the pty exiting ends a tile (on_exit).
    s0 = on_hook(initial(1), hook("SessionStart", source="startup"), 2)
    for reason in ("resume", "clear", "prompt_input_exit", "other", None):
        assert on_hook(s0, hook("SessionEnd", reason=reason), 3) == s0


def test_resume_or_clear_session_start_goes_idle():
    s = on_hook(initial(1), hook("Stop", last_assistant_message="old reply"), 2)
    for source in ("resume", "clear"):
        n = on_hook(s, hook("SessionStart", source=source), 3)
        assert (n.state, n.since, n.message, n.ended) == ("idle", 3, "", False)


def test_compact_session_start_keeps_state():
    s = on_hook(initial(1), hook("UserPromptSubmit"), 2)  # auto-compact can run mid-turn
    assert on_hook(s, hook("SessionStart", source="compact"), 3) == s


def test_unknown_event_unchanged():
    s0 = initial(1)
    assert on_hook(s0, hook("PreToolUse"), 2) == s0
    assert on_hook(s0, {}, 2) == s0


def test_same_state_keeps_since():
    s = on_hook(initial(1), hook("UserPromptSubmit"), 2)
    s = on_hook(s, hook("UserPromptSubmit"), 9)
    assert s.since == 2


def test_ended_status_ignores_later_hooks():
    s = on_exit(initial(1), 2)
    assert on_hook(s, hook("UserPromptSubmit"), 3) == s
    assert on_input(s, "x", 3) == s
    assert on_focus(s, 3) == s
    assert dismiss(s, 3) == s


def test_input_in_permission_goes_working():
    s = on_hook(initial(1), hook("Notification", notification_type="permission_prompt", message="m"), 2)
    s = on_input(s, "1", 3)
    assert (s.state, s.since) == ("working", 3)


def test_input_otherwise_unchanged():
    s = on_hook(initial(1), hook("Stop", last_assistant_message="a"), 2)
    assert on_input(s, "y", 3) == s


def test_focus_your_turn_goes_idle():
    s = on_hook(initial(1), hook("Stop"), 2)
    assert on_focus(s, 3).state == "idle"


def test_focus_otherwise_unchanged():
    s = on_hook(initial(1), hook("UserPromptSubmit"), 2)
    assert on_focus(s, 3) == s


def test_dismiss_your_turn_goes_idle():
    s = on_hook(initial(1), hook("Stop"), 2)
    assert dismiss(s, 3).state == "idle"


def test_dismiss_otherwise_unchanged():
    s = on_hook(initial(1), hook("UserPromptSubmit"), 2)
    assert dismiss(s, 3) == s


def test_exit_marks_ended():
    assert on_exit(initial(1), 2).ended is True


def _perm():
    return on_hook(initial(1), hook("Notification", notification_type="permission_prompt", message="m"), 2)


@pytest.mark.parametrize("data", ["\x1b[A", "\x1b[B", "\x1b[C", "\x1b[D", "\x1bOA", "\x1bOD",
                                  "\x1b[I", "\x1b[O", "y", ""])
def test_navigation_and_focus_keep_permission(data):
    s = _perm()
    assert on_input(s, data, 3) == s


@pytest.mark.parametrize("data", ["1", "9", "\r", "\n", "\x1b"])
def test_answers_clear_permission(data):
    assert on_input(_perm(), data, 3).state == "working"


def test_session_start_compact_while_working_unchanged():
    s = on_hook(initial(1), hook("UserPromptSubmit"), 2)
    assert on_hook(s, hook("SessionStart", source="compact"), 3) == s


def test_interrupt_ends_the_turn():
    # Claude Code fires no Stop hook when Esc interrupts a turn: the hub reads "Interrupted" off the screen
    s = st.on_hook(st.initial(0), {"hook_event_name": "UserPromptSubmit"}, 1)
    assert st.on_interrupt(s, 2).state == "your_turn"
    perm = st.on_hook(s, {"hook_event_name": "Notification", "notification_type": "permission_prompt"}, 2)
    assert st.on_interrupt(perm, 3).state == "your_turn"


def test_interrupt_otherwise_unchanged():
    idle = st.on_hook(st.initial(0), {"hook_event_name": "SessionStart"}, 1)
    assert st.on_interrupt(idle, 2) == idle
    ended = st.on_exit(st.on_hook(idle, {"hook_event_name": "UserPromptSubmit"}, 2), 3)
    assert st.on_interrupt(ended, 4) == ended


def test_stop_failure_ends_the_turn():
    s = on_hook(on_hook(initial(1), hook("UserPromptSubmit"), 2), hook("StopFailure", error="rate_limit",
                                                                        last_assistant_message="partial"), 3)
    assert (s.state, s.since, s.message) == ("your_turn", 3, "partial")


def test_auto_resume_fired_goes_working():
    s = on_hook(initial(1), hook("StopFailure", error="rate_limit"), 2)
    s = on_hook(s, hook("Notification", notification_type="quota_auto_resume_fired"), 3)
    assert s.state == "working"


def test_auto_resume_stale_and_disabled_leave_the_state():
    s = on_hook(initial(1), hook("StopFailure", error="rate_limit"), 2)
    for kind in ("quota_auto_resume_stale", "quota_auto_resume_disabled"):
        assert on_hook(s, hook("Notification", notification_type=kind), 3) == s
