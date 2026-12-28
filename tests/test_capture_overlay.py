from gyrus.capture import overlay


def test_guarded_passes_args_and_result_through():
    assert overlay.guarded(lambda a, b: a + b, lambda: None)(1, 2) == 3


def test_guarded_logs_and_cancels_instead_of_raising():
    calls = []

    def boom(sender, e):
        raise RuntimeError("paint failed")

    overlay.guarded(boom, lambda: calls.append("cancel"))(None, None)
    assert calls == ["cancel"]


def test_guarded_survives_a_failing_cancel():
    def bad():
        raise RuntimeError("close failed")

    overlay.guarded(lambda: 1 / 0, bad)()  # must not raise


def test_second_select_while_one_is_open_returns_none_at_once():
    assert overlay._lock.acquire(blocking=False)
    try:
        assert overlay.select_region() is None
        assert overlay.select_frozen() is None
    finally:
        overlay._lock.release()
