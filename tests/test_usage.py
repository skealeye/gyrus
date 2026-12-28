from gyrus.usage import Limits, LimitsStore, limits_from, session_stats

REAL = {
    "effort": {"level": "medium"},
    "model": {"id": "claude-opus-5-5", "display_name": "Opus 5.5"},
    "cost": {"total_cost_usd": 0, "total_duration_ms": 1364},
    "context_window": {"total_input_tokens": 0, "total_output_tokens": 0, "context_window_size": 1000000,
                       "current_usage": None, "used_percentage": None, "remaining_percentage": None},
}


def rl(pct, resets=1000, **extra):
    return {"rate_limits": {"five_hour": {"used_percentage": pct, "resets_at": resets}, **extra}}


def test_stats_from_real_record():
    s = session_stats(REAL, None)
    assert s.model_id == "claude-opus-5-5" and s.model_name == "Opus 5.5" and s.effort == "medium"
    assert s.tokens_in == 0 and s.tokens_out == 0 and s.cost_usd == 0
    assert s.context_pct is None and s.share_5h is None


def test_stats_bad_types_are_none():
    s = session_stats({"context_window": None, "model": None,
                       "cost": {"total_cost_usd": "1.5"}}, None)
    assert s.model_id is None and s.model_name is None and s.cost_usd is None
    s = session_stats({"context_window": {"total_input_tokens": "9", "used_percentage": "34"}}, None)
    assert s.tokens_in is None and s.context_pct is None
    assert session_stats("junk", None).effort is None


def test_share_5h_sums_rises():
    a = session_stats(rl(10), None)
    b = session_stats(rl(12), a)
    c = session_stats(rl(15), b)
    assert c.share_5h == 5
    assert session_stats(rl(3), c).share_5h == 5  # a drop is ignored
    assert session_stats(REAL, c).share_5h == 5  # no rate_limits keeps the sum


def test_share_5h_resets_when_window_changes():
    a = session_stats(rl(10, 1000), None)
    b = session_stats(rl(14, 1000), a)
    assert b.share_5h == 4
    c = session_stats(rl(2, 9000), b)
    assert c.share_5h == 0
    assert session_stats(rl(5, 9000), c).share_5h == 3


def test_limits_absent_returns_none():
    assert limits_from(REAL, 5.0) is None
    assert limits_from({"rate_limits": None}, 5.0) is None


def test_limits_partial():
    lim = limits_from(rl(40, 1234), 7.0)
    assert lim == Limits({"pct": 40, "resets_at": 1234}, None, 7.0)


def test_limits_store_roundtrip_and_corrupt_file_returns_none(tmp_path):
    store = LimitsStore(tmp_path / "limits.json")
    assert store.load() is None
    lim = Limits({"pct": 40, "resets_at": 1234}, {"pct": 5, "resets_at": 99}, 7.0)
    store.save(lim)
    assert store.load() == lim
    (tmp_path / "limits.json").write_text("{not json", encoding="utf-8")
    assert store.load() is None
    LimitsStore(tmp_path / "nodir" / "x.json").save(lim)  # never raises


def test_share_5h_rebaselines_when_others_worked():
    a = session_stats(rl(10), None)
    b = session_stats(rl(20), a, others_worked=True)  # another session may have used the 10 points
    assert b.share_5h == 0
    c = session_stats(rl(23), b)  # measured from the new baseline
    assert c.share_5h == 3
    d = session_stats(rl(30, 9000), c, others_worked=True)  # a new window still resets the sum
    assert d.share_5h == 0


def test_merge_limits_ignores_idle_sessions_stale_readings():
    from gyrus.usage import merge_limits
    cur = Limits({"pct": 40, "resets_at": 1000}, {"pct": 9, "resets_at": 5000}, 10.0)
    stale = Limits({"pct": 35, "resets_at": 1000}, {"pct": 8, "resets_at": 5000}, 20.0)
    m = merge_limits(stale, cur)
    assert m == Limits({"pct": 40, "resets_at": 1000}, {"pct": 9, "resets_at": 5000}, 20.0)
    no_five = Limits(None, {"pct": 3, "resets_at": 5000}, 25.0)      # idle session whose 5-hour window passed
    assert merge_limits(no_five, m) == Limits({"pct": 40, "resets_at": 1000}, {"pct": 9, "resets_at": 5000}, 25.0)
    up = Limits({"pct": 45, "resets_at": 1000}, None, 30.0)
    assert merge_limits(up, m) == Limits({"pct": 45, "resets_at": 1000}, None, 30.0)
    fresh = Limits({"pct": 2, "resets_at": 9000}, {"pct": 8, "resets_at": 6000}, 40.0)
    assert merge_limits(fresh, m) == fresh  # a new window takes the new value
    assert merge_limits(fresh, None) == fresh
    assert merge_limits(no_five, None) == no_five


def test_merge_limits_follows_the_weekly_down():
    """v1.0.38: the server lowered the weekly % 91 -> 74 as a new 5-hour window began; the meter stuck at 91."""
    from gyrus.usage import merge_limits
    cur = Limits({"pct": 100, "resets_at": 1000}, {"pct": 91, "resets_at": 5000}, 10.0)
    new = Limits({"pct": 3, "resets_at": 2000}, {"pct": 74, "resets_at": 5000}, 20.0)
    assert merge_limits(new, cur) == new
