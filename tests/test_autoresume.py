"""Auto-resume rules (v1.0.43): pure, no hub."""

from gyrus import autoresume as ar
from gyrus.usage import Limits


def lim(five=None, seven=None):
    return Limits(five, seven, 0.0)


def test_limit_stop_only_for_a_rate_limit_stop_failure():
    assert ar.is_limit_stop({"hook_event_name": "StopFailure", "error": "rate_limit"})
    assert not ar.is_limit_stop({"hook_event_name": "StopFailure", "error": "server_error"})
    assert not ar.is_limit_stop({"hook_event_name": "StopFailure"})
    assert not ar.is_limit_stop({"hook_event_name": "Stop", "error": "rate_limit"})


def test_notice_kinds():
    n = lambda kind: {"hook_event_name": "Notification", "notification_type": kind}
    assert ar.notice(n("quota_auto_resume_fired")) == "fired"
    assert ar.notice(n("quota_auto_resume_stale")) == "stale"
    assert ar.notice(n("quota_auto_resume_disabled")) == "disabled"
    assert ar.notice(n("permission_prompt")) is None
    assert ar.notice({"hook_event_name": "Stop", "notification_type": "quota_auto_resume_fired"}) is None


def test_reset_picks_the_full_window():
    now = 1000.0
    assert ar.reset_at(lim({"pct": 100, "resets_at": 5000}, {"pct": 40, "resets_at": 90000}), now) == 5000
    assert ar.reset_at(lim({"pct": 30, "resets_at": 5000}, {"pct": 100, "resets_at": 90000}), now) == 90000


def test_reset_both_full_takes_the_later():
    assert ar.reset_at(lim({"pct": 100, "resets_at": 5000}, {"pct": 100, "resets_at": 90000}), 1000.0) == 90000


def test_reset_none_full_takes_the_soonest_future_one():
    now = 1000.0
    assert ar.reset_at(lim({"pct": 97, "resets_at": 5000}, {"pct": 80, "resets_at": 90000}), now) == 5000
    assert ar.reset_at(lim({"pct": 97, "resets_at": 500}, {"pct": 80, "resets_at": 90000}), now) == 90000  # 5h one is past


def test_reset_full_but_past_is_kept():  # the limit has lifted already: resume soon
    assert ar.reset_at(lim({"pct": 100, "resets_at": 500}, None), 1000.0) == 500


def test_reset_unknown():
    assert ar.reset_at(None, 1.0) is None
    assert ar.reset_at(lim({"pct": 100, "resets_at": None}, None), 1.0) is None
    assert ar.reset_at(lim({"pct": 10, "resets_at": 500}, None), 1000.0) is None  # nothing ahead


def test_fallback_time_adds_grace_and_never_lies_in_the_past():
    assert ar.fallback_at(5000, 1000.0) == 5000 + ar.GRACE_SECONDS
    assert ar.fallback_at(500, 1000.0) == 1000.0 + ar.GRACE_SECONDS
    assert ar.fallback_at(None, 1000.0) is None


def test_wait_line_on_screen():
    assert ar.waiting_on_screen(["", "  Usage limit reached · set to continue automatically at 3:45pm", ""])
    assert ar.waiting_on_screen(["Continuing automatically at 3:45pm · esc to cancel"])
    assert not ar.waiting_on_screen(["Usage limit reached · limit resets 3:45pm", "❯"])


def test_blocked():
    assert ar.blocked("idle", True, False) is None
    assert ar.blocked("your_turn", True, False) is None
    assert ar.blocked("idle", False, False) == "draft"
    assert ar.blocked("working", True, False) == "busy"
    assert ar.blocked("permission", True, False) == "busy"
    assert ar.blocked("idle", True, True) == "busy"  # a command mid-submit or a menu open
