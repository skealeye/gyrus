import asyncio

from gyrus.instance import clear_instance, hand_off, read_instance, write_instance
from gyrus.server.hub import Hub
from tests.server.test_hub import TOKEN, Spawns


def test_instance_round_trip_and_clear_only_own_pid(tmp_path):
    p = tmp_path / "instance.json"
    assert read_instance(p) is None
    write_instance(p, 1234, "tok", 99)
    assert read_instance(p) == {"port": 1234, "token": "tok", "pid": 99}
    clear_instance(p, 5)
    assert read_instance(p) is not None
    clear_instance(p, 99)
    assert read_instance(p) is None and not p.exists()
    clear_instance(p, 99)  # already gone is fine


def test_read_instance_ignores_garbage(tmp_path):
    p = tmp_path / "instance.json"
    p.write_text("{nope", encoding="utf-8")
    assert read_instance(p) is None


def test_hand_off_false_when_nothing_listens():
    assert hand_off({"port": 1, "token": "x"}, None, timeout=0.5) is False
    assert hand_off({}, None, timeout=0.5) is False


async def test_hand_off_true_against_hub():
    fronted = []
    hub = Hub(Spawns(), TOKEN, on_front=lambda: fronted.append(1))
    port = await hub.serve()
    try:
        ok = await asyncio.to_thread(hand_off, {"port": port, "token": TOKEN}, "C:/x", 5.0)
        for _ in range(100):
            if fronted:
                break
            await asyncio.sleep(0.02)
        assert ok is True and fronted == [1]
        bad = await asyncio.to_thread(hand_off, {"port": port, "token": "wrong"}, None, 2.0)
        assert bad is False
    finally:
        await hub.close()


def test_hand_off_bounded_by_overall_deadline():
    import threading
    import time

    from websockets.sync.server import serve

    stop = threading.Event()

    def chatter(ws):
        while not stop.is_set():
            try:
                ws.send('{"t":"noise"}')
            except Exception:
                return
            time.sleep(0.02)

    with serve(chatter, "127.0.0.1", 0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.socket.getsockname()[1]
        start = time.monotonic()
        assert hand_off({"port": port, "token": "x"}, None, timeout=0.6) is False
        assert time.monotonic() - start < 1.5
        stop.set()
        server.shutdown()


class FakeWin:
    def __init__(self, log):
        self.log = log

    def restore(self):
        self.log.append("restore")

    def show(self):
        self.log.append("show")


def test_front_window_restores_only_when_minimized_then_raises():
    from gyrus.instance import front_window
    log = []
    front_window(FakeWin(log), minimized=lambda: False, foreground=lambda: log.append("fg"))
    assert log == ["show", "fg"]  # a maximized window stays maximized
    log.clear()
    front_window(FakeWin(log), minimized=lambda: True, foreground=lambda: log.append("fg"))
    assert log == ["restore", "show", "fg"]


def test_front_window_tolerates_no_window_and_failures():
    from gyrus.instance import front_window
    front_window(None)
    log = []

    def boom():
        raise OSError("no")
    front_window(FakeWin(log), minimized=boom, foreground=boom)
    assert log == ["restore", "show"]


def test_hand_off_to_grants_foreground_before_handing_off():
    from gyrus.instance import hand_off_to
    log = []
    ok = hand_off_to({"pid": 42, "port": 1, "token": "x"}, "C:/f",
                     allow=lambda pid: log.append(("allow", pid)),
                     send=lambda info, folder: log.append(("send", folder)) or True)
    assert ok is True and log == [("allow", 42), ("send", "C:/f")]


def test_hand_off_to_ignores_a_failing_grant():
    from gyrus.instance import hand_off_to

    def boom(pid):
        raise OSError("no")
    assert hand_off_to({"pid": 1}, None, allow=boom, send=lambda i, f: True) is True
