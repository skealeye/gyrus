import json

from gyrus.spool import SpoolTailer


def write(path, text):
    with open(path, "ab") as f:
        f.write(text.encode("utf-8"))


def test_tailer_returns_only_new_complete_lines(tmp_path):
    path = tmp_path / "spool.jsonl"
    path.write_text('{"a": 1}\n', encoding="utf-8")
    tailer = SpoolTailer(path, from_end=False)
    assert tailer.poll() == [{"a": 1}]
    assert tailer.poll() == []
    write(path, '{"b": 2}\n{"c"')  # second line is still being written
    assert tailer.poll() == [{"b": 2}]
    write(path, ': 3}\n')
    assert tailer.poll() == [{"c": 3}]


def test_tailer_skips_bad_json(tmp_path):
    path = tmp_path / "spool.jsonl"
    path.write_text('not json\n{"ok": true}\n[1, 2]\n\xff\n', encoding="latin-1")
    assert SpoolTailer(path, from_end=False).poll() == [{"ok": True}]


def test_tailer_starts_at_end(tmp_path):
    path = tmp_path / "spool.jsonl"
    path.write_text('{"old": 1}\n', encoding="utf-8")
    tailer = SpoolTailer(path)
    assert tailer.poll() == []
    write(path, json.dumps({"new": 1}) + "\n")
    assert tailer.poll() == [{"new": 1}]


def test_tailer_missing_file_is_empty(tmp_path):
    tailer = SpoolTailer(tmp_path / "nope.jsonl")
    assert tailer.poll() == []
    write(tmp_path / "nope.jsonl", '{"x": 1}\n')
    assert tailer.poll() == [{"x": 1}]


def test_tailer_resets_when_file_shrinks(tmp_path):
    path = tmp_path / "spool.jsonl"
    path.write_text('{"a": 1}\n{"b": 2}\n', encoding="utf-8")
    tailer = SpoolTailer(path, from_end=False)
    assert len(tailer.poll()) == 2
    path.write_text('{"c": 3}\n', encoding="utf-8")
    assert tailer.poll() == [{"c": 3}]


# ---- v1.0.8: the spool is cut down at startup ----

def test_rotate_truncates_a_large_spool(tmp_path):
    from gyrus.spool import rotate_spool
    spool = tmp_path / "spool.jsonl"
    spool.write_bytes(b'{"a": 1}\n' * 1000)
    assert rotate_spool(tmp_path, max_bytes=100) is True
    assert spool.stat().st_size == 0
    write(spool, '{"b": 2}\n')  # appends keep working
    assert SpoolTailer(spool, from_end=False).poll() == [{"b": 2}]


def test_rotate_leaves_a_small_or_missing_spool(tmp_path):
    from gyrus.spool import rotate_spool
    assert rotate_spool(tmp_path, max_bytes=100) is False
    spool = tmp_path / "spool.jsonl"
    spool.write_bytes(b'{"a": 1}\n')
    assert rotate_spool(tmp_path, max_bytes=100) is False
    assert spool.stat().st_size == 9


def test_rotate_waits_for_the_hook_writers_lock(tmp_path):
    import msvcrt
    import threading
    import time
    from gyrus.spool import rotate_spool
    spool = tmp_path / "spool.jsonl"
    spool.write_bytes(b"x" * 500)
    with open(tmp_path / "spool.lock", "ab") as lock:  # a hook process is appending
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        result = []
        t = threading.Thread(target=lambda: result.append(rotate_spool(tmp_path, max_bytes=100, lock_timeout=5)))
        t.start()
        time.sleep(0.3)
        assert spool.stat().st_size == 500  # not touched while the writer holds the lock
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        t.join(5)
    assert result == [True] and spool.stat().st_size == 0


def test_rotate_gives_up_when_the_lock_is_never_released(tmp_path):
    import msvcrt
    from gyrus.spool import rotate_spool
    spool = tmp_path / "spool.jsonl"
    spool.write_bytes(b"x" * 500)
    with open(tmp_path / "spool.lock", "ab") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        assert rotate_spool(tmp_path, max_bytes=100, lock_timeout=0.2) is False
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
    assert spool.stat().st_size == 500
