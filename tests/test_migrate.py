from pathlib import Path

from gyrus import migrate
from gyrus.migrate import MARKER_NAME, NOTE_NAME, STILL_OPEN, migrate_at_startup, migrate_data


def _old(tmp_path) -> Path:
    old = tmp_path / "Mainframe"
    (old / "sessions").mkdir(parents=True)
    (old / "settings.json").write_text('{"a": 1}')
    (old / "sessions" / "s1.json").write_text("x")
    (old / "instance.json").write_text('{"port": 1}')
    (old / "hub.lock").write_text("")
    return old


def test_copies_once(tmp_path):
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    assert migrate_data(old, new) == "copied"
    assert (new / "settings.json").read_text() == '{"a": 1}'
    assert (new / "sessions" / "s1.json").read_text() == "x"
    assert (old / "settings.json").exists()  # the old folder stays as a backup
    assert not (tmp_path / "Gyrus.migrating").exists()


def test_migration_skips_instance_and_never_repeats(tmp_path):
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    migrate_data(old, new)
    assert not (new / "instance.json").exists()
    assert not (new / "hub.lock").exists()
    (new / "settings.json").write_text('{"a": 2}')  # edited after the move
    assert migrate_data(old, new) == "skipped-exists"
    assert (new / "settings.json").read_text() == '{"a": 2}'


def test_no_old_folder(tmp_path):
    assert migrate_data(tmp_path / "Mainframe", tmp_path / "Gyrus") == "no-old"
    assert not (tmp_path / "Gyrus").exists()


def test_note_written(tmp_path):
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    migrate_data(old, new)
    text = (old / NOTE_NAME).read_text(encoding="utf-8")
    assert str(new) in text and "backup" in text
    assert not (new / NOTE_NAME).exists()


def test_bridge_created_folder_still_migrates(tmp_path):
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    new.mkdir()
    (new / "spool.lock").write_text("")
    (new / "spool.jsonl").write_text("hook")
    assert migrate_data(old, new) == "copied"
    assert (new / "settings.json").read_text() == '{"a": 1}'
    assert (new / "spool.jsonl").read_text() == "hook"


def test_existing_files_never_overwritten(tmp_path):
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    new.mkdir()
    (new / "settings.json").write_text('{"a": 9}')
    migrate_data(old, new)
    assert (new / "settings.json").read_text() == '{"a": 9}'
    assert (new / "sessions" / "s1.json").read_text() == "x"


def test_marker_prevents_repeat(tmp_path):
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    migrate_data(old, new)
    assert (new / MARKER_NAME).exists()
    (old / "later.json").write_text("y")
    assert migrate_data(old, new) == "skipped-exists"
    assert not (new / "later.json").exists()


def test_error_leaves_no_marker(tmp_path, monkeypatch):
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    real = migrate.shutil.copy2

    def boom(src, dst, **kw):
        Path(dst).write_text("half")
        raise OSError("locked")
    monkeypatch.setattr(migrate.shutil, "copy2", boom)
    assert migrate_data(old, new) == "failed"
    assert not (new / MARKER_NAME).exists()
    assert not list(new.glob("*.migrating")) and not (old / NOTE_NAME).exists()
    monkeypatch.setattr(migrate.shutil, "copy2", real)  # next start retries and succeeds
    assert migrate_data(old, new) == "copied"
    assert (new / "settings.json").read_text() == '{"a": 1}'


def test_stale_temp_is_replaced(tmp_path):
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    new.mkdir()
    (new / "settings.json.migrating").write_text("junk")
    assert migrate_data(old, new) == "copied"
    assert (new / "settings.json").read_text() == '{"a": 1}'
    assert not (new / "settings.json.migrating").exists()


def _running_old(tmp_path, body='{"port": 5555, "token": "t", "pid": 4242}'):
    old = _old(tmp_path)
    (old / "instance.json").write_text(body)
    return old, tmp_path / "Gyrus"


def test_old_mainframe_still_open_blocks_migration(tmp_path):
    old, new = _running_old(tmp_path)
    said = []
    assert migrate_at_startup(old, new, alive=lambda pid: pid == 4242, hub_answers=lambda port: port == 5555,
                              notify=said.append) is False
    assert said == [STILL_OPEN] and not new.exists()
    # once it is closed, the next start migrates
    assert migrate_at_startup(old, new, alive=lambda pid: False, hub_answers=lambda port: False,
                              notify=said.append) is True
    assert (new / "settings.json").exists() and len(said) == 1


def test_stale_instance_with_reused_pid_migrates(tmp_path):
    old, new = _running_old(tmp_path)
    said = []
    assert migrate_at_startup(old, new, alive=lambda pid: True, hub_answers=lambda port: False,
                              notify=said.append) is True
    assert said == [] and (new / "settings.json").exists()


def test_instance_without_port_checks_process_image(tmp_path):
    old, new = _running_old(tmp_path, '{"pid": 4242}')
    said = []
    assert migrate_at_startup(old, new, alive=lambda pid: True, image_ok=lambda pid: False,
                              notify=said.append) is True
    new.rmdir() if new.exists() and not any(new.iterdir()) else None
    assert migrate_at_startup(old, tmp_path / "Other", alive=lambda pid: True, image_ok=lambda pid: True,
                              notify=said.append) is False


def test_tcp_answers_detects_a_listener():
    import socket
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    assert migrate.tcp_answers(port) is True
    srv.close()
    assert migrate.tcp_answers(port) is False


def test_bridge_created_subfolder_is_merged(tmp_path):
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    (new / "sessions").mkdir(parents=True)
    (new / "sessions" / "s2.json").write_text("bridge")
    (new / "sessions" / "s1.json").write_text("newer")
    (old / "sessions" / "s3.json").write_text("z")
    assert migrate_data(old, new) == "copied"
    assert (new / "sessions" / "s2.json").read_text() == "bridge"
    assert (new / "sessions" / "s1.json").read_text() == "newer"  # never overwritten
    assert (new / "sessions" / "s3.json").read_text() == "z"  # the missing one arrives


def test_failed_copy_tells_the_user_and_does_not_start(tmp_path, monkeypatch):
    old, new = _old(tmp_path), tmp_path / "Gyrus"

    def boom(src, dst, **kw):
        raise OSError("locked")
    monkeypatch.setattr(migrate.shutil, "copy2", boom)
    said = []
    assert migrate_at_startup(old, new, alive=lambda pid: False, notify=said.append) is False
    assert said == [migrate.COPY_FAILED]
    assert not (new / MARKER_NAME).exists()


def test_migration_runs_under_the_named_lock(tmp_path):
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    events = []

    from contextlib import contextmanager

    @contextmanager
    def lock(name):
        events.append(("enter", name, (new / MARKER_NAME).exists()))
        yield True
        events.append(("exit", (new / MARKER_NAME).exists()))
    assert migrate_at_startup(old, new, alive=lambda pid: False, lock=lock) is True
    assert events == [("enter", "Local\GyrusMigration", False), ("exit", True)]


def test_concurrent_start_waits_then_skips(tmp_path, monkeypatch):
    """The second start waits on the lock; by the time it gets it, the first has finished, so it copies nothing."""
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    from contextlib import contextmanager

    @contextmanager
    def lock(name):
        assert migrate_data(old, new) == "copied"  # the other process held the lock and finished meanwhile
        (new / "settings.json").write_text('{"a": 2}')  # and the user already changed something there
        monkeypatch.setattr(migrate, "_copy_item", lambda s, d: copies.append(d))
        yield True
    copies = []
    assert migrate_at_startup(old, new, alive=lambda pid: False, lock=lock) is True
    assert copies == [] and (new / "settings.json").read_text() == '{"a": 2}'


def test_lock_timeout_does_not_start(tmp_path):
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    from contextlib import contextmanager

    @contextmanager
    def lock(name):
        yield False  # never got it
    said = []
    assert migrate_at_startup(old, new, alive=lambda pid: False, notify=said.append, lock=lock) is False
    assert said == [migrate.COPY_FAILED] and not (new / MARKER_NAME).exists()


def test_real_named_lock_serializes_two_threads(tmp_path):
    import threading
    import time
    name = f"Local\GyrusMigrationTest-{tmp_path.name}"
    order = []
    inside = threading.Event()

    def first():
        with migrate.migration_lock(name) as got:
            order.append(("a-in", got))
            inside.set()
            time.sleep(0.3)
            order.append("a-out")

    t = threading.Thread(target=first)
    t.start()
    inside.wait(5)
    with migrate.migration_lock(name) as got:
        order.append(("b-in", got))
    t.join()
    assert order == [("a-in", True), "a-out", ("b-in", True)]


def test_temp_names_are_unique_per_process(tmp_path):
    a = migrate._temp_for(tmp_path / "settings.json")
    b = migrate._temp_for(tmp_path / "settings.json")
    assert a != b
    assert a.name.startswith("settings.json.migrating-") and migrate._is_temp(a.name) and migrate._is_temp(b.name)
    assert str(__import__("os").getpid()) in a.name


def test_other_process_temp_is_not_touched_mid_copy(tmp_path, monkeypatch):
    """A copy writes only its own temp name, never a fixed one another process could be writing."""
    old, new = _old(tmp_path), tmp_path / "Gyrus"
    real = migrate.shutil.copy2
    seen = []

    def spy(src, dst, **kw):
        seen.append(Path(dst).name)
        return real(src, dst, **kw)
    monkeypatch.setattr(migrate.shutil, "copy2", spy)
    migrate_data(old, new)
    assert seen and all(n.startswith("settings.json.migrating-") for n in seen if n.startswith("settings.json"))


# --- Gyrus: the data may sit in a Codemander folder (newest), a Mainframe folder, or both ---

def _codemander(tmp_path) -> Path:
    """What a Codemander v1.0.x folder looks like: its own data, the marker of its copy from Mainframe, no note."""
    cm = tmp_path / "Codemander"
    cm.mkdir()
    (cm / "settings.json").write_text('{"theme": "Nord"}')
    (cm / "sessions.json").write_text("[1]")
    (cm / MARKER_NAME).write_text("")
    (cm / "instance.json").write_text('{"port": 1}')
    return cm


def _olds(tmp_path):
    return [tmp_path / "Codemander", tmp_path / "Mainframe"]


def test_codemander_data_is_carried_over_and_kept(tmp_path):
    cm, new = _codemander(tmp_path), tmp_path / "Gyrus"
    assert migrate_at_startup(_olds(tmp_path), new, alive=lambda pid: False) is True
    assert (new / "settings.json").read_text() == '{"theme": "Nord"}'
    assert (new / "sessions.json").read_text() == "[1]"
    assert (new / MARKER_NAME).exists() and not (new / "instance.json").exists()
    assert (cm / "settings.json").exists() and (cm / "sessions.json").exists()  # the old folder is never deleted
    assert (cm / NOTE_NAME).exists()


def test_codemanders_own_marker_is_not_copied_before_the_copy_is_done(tmp_path, monkeypatch):
    cm, new = _codemander(tmp_path), tmp_path / "Gyrus"
    real = migrate._copy_item

    def boom(src, dest):
        if src.name == "sessions.json":
            raise OSError("disk")
        real(src, dest)

    monkeypatch.setattr(migrate, "_copy_item", boom)
    assert migrate_data(cm, new) == "failed"
    assert not (new / MARKER_NAME).exists()  # a copied marker would make the retry skip the rest


def test_codemander_wins_over_mainframe_and_they_are_not_merged(tmp_path):
    _old(tmp_path)
    (tmp_path / "Mainframe" / "legacy-only.json").write_text("m")
    _codemander(tmp_path)
    new = tmp_path / "Gyrus"
    assert migrate_at_startup(_olds(tmp_path), new, alive=lambda pid: False) is True
    assert (new / "settings.json").read_text() == '{"theme": "Nord"}'
    assert not (new / "legacy-only.json").exists() and not (new / "sessions").exists()


def test_mainframe_is_used_when_there_is_no_codemander_folder(tmp_path):
    _old(tmp_path)
    new = tmp_path / "Gyrus"
    assert migrate_at_startup(_olds(tmp_path), new, alive=lambda pid: False) is True
    assert (new / "settings.json").read_text() == '{"a": 1}' and (new / "sessions" / "s1.json").exists()
    assert (tmp_path / "Mainframe" / "settings.json").exists()


def test_an_empty_or_note_only_codemander_folder_falls_back_to_mainframe(tmp_path):
    _old(tmp_path)
    cm = tmp_path / "Codemander"
    cm.mkdir()
    (cm / NOTE_NAME).write_text("x")
    (cm / "MOVED-TO-CODEMANDER.txt").write_text("x")
    assert migrate.pick_old(_olds(tmp_path)) == tmp_path / "Mainframe"
    assert migrate.pick_old([tmp_path / "nope"]) is None


def test_the_old_notes_are_not_copied(tmp_path):
    old = _old(tmp_path)
    (old / "MOVED-TO-CODEMANDER.txt").write_text("old note")
    new = tmp_path / "Gyrus"
    assert migrate_data(old, new) == "copied"
    assert not (new / "MOVED-TO-CODEMANDER.txt").exists()


def test_no_old_folders_at_all_is_a_normal_first_run(tmp_path):
    new = tmp_path / "Gyrus"
    assert migrate_at_startup(_olds(tmp_path), new, alive=lambda pid: False) is True
    assert not (new / MARKER_NAME).exists()


def test_a_running_codemander_blocks_the_copy_even_when_mainframe_is_the_source(tmp_path):
    _old(tmp_path)
    cm = tmp_path / "Codemander"
    cm.mkdir()
    (cm / "instance.json").write_text('{"port": 5555, "token": "t", "pid": 4242}')
    said, new = [], tmp_path / "Gyrus"
    assert migrate_at_startup(_olds(tmp_path), new, alive=lambda pid: pid == 4242,
                              hub_answers=lambda port: True, notify=said.append) is False
    assert said == [STILL_OPEN] and not new.exists()


def test_a_second_launch_after_the_copy_does_not_copy_again(tmp_path):
    cm, new = _codemander(tmp_path), tmp_path / "Gyrus"
    assert migrate_at_startup(_olds(tmp_path), new, alive=lambda pid: False) is True
    (new / "settings.json").write_text('{"theme": "mine"}')
    (cm / "extra.json").write_text("later")
    assert migrate_at_startup(_olds(tmp_path), new, alive=lambda pid: False) is True
    assert (new / "settings.json").read_text() == '{"theme": "mine"}' and not (new / "extra.json").exists()
