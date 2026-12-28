import json
import os
from pathlib import Path

from gyrus import conversations, transcript
from gyrus.conversations import (OUTSIDE_SECONDS, find_transcript, folder_slug, list_conversations, outside,
                                     transcript_cwd)

NOW = 2_000_000_000.0


def write(root: Path, cid: str, cwd: str, questions: list[str], mtime: float, slug: str | None = None) -> Path:
    d = root / (slug or folder_slug(cwd))
    d.mkdir(parents=True, exist_ok=True)
    recs = [{"type": "summary", "summary": "x"}]
    for i, q in enumerate(questions):
        recs.append({"type": "user", "cwd": cwd, "timestamp": f"2026-01-01T10:0{i}:00.000Z",
                     "message": {"role": "user", "content": q}})
        recs.append({"type": "assistant", "timestamp": f"2026-01-01T10:0{i}:05.000Z",
                     "message": {"role": "assistant", "content": [{"type": "text", "text": f"re {q}"}]}})
    p = d / f"{cid}.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in recs) + "\n", encoding="utf-8")
    os.utime(p, (mtime, mtime))
    return p


def test_folder_slug():
    assert folder_slug("D:\\Git") == "D--Git"
    assert folder_slug("C:\\Users\\a.b") == "C--Users-a-b"


def test_transcript_cwd(tmp_path):
    p = write(tmp_path, "a", "D:\\Git", ["hi"], NOW)
    assert transcript_cwd(p) == "D:\\Git"
    assert transcript_cwd(tmp_path / "nope.jsonl") is None


def test_list_filters_by_cwd_and_orders_newest_first(tmp_path):
    write(tmp_path, "old", "D:\\Git", ["a1", "a2"], NOW - 100)
    write(tmp_path, "new", "D:\\Git", ["b1"], NOW - 10)
    write(tmp_path, "other", "d:\\git-other", ["c"], NOW, slug=folder_slug("D:\\Git"))  # same dir, other cwd
    rows = list_conversations(tmp_path, "d:\\git")  # normcase match
    assert [r["id"] for r in rows] == ["new", "old"]
    old = rows[1]
    assert old["first"] == "a1" and old["last"] == "a2" and old["count"] == 2
    assert old["questions"] == ["a1", "a2"] and old["mtime"] == NOW - 100
    assert old["at"] == transcript.history(tmp_path / folder_slug("D:\\Git") / "old.jsonl")[-1].at
    assert rows[0]["mtime"] == NOW - 10


def test_list_missing_root_or_folder(tmp_path):
    assert list_conversations(tmp_path / "nope", "D:\\Git") == []
    assert list_conversations(tmp_path, "D:\\Git") == []
    assert outside(tmp_path / "nope", NOW, set()) == []


def test_list_skips_questionless(tmp_path):
    write(tmp_path, "empty", "D:\\Git", [], NOW)
    write(tmp_path, "ok", "D:\\Git", ["q"], NOW)
    assert [r["id"] for r in list_conversations(tmp_path, "D:\\Git")] == ["ok"]


def test_find_transcript(tmp_path):
    p = write(tmp_path, "abc", "D:\\Git", ["q"], NOW)
    assert find_transcript(tmp_path, "abc") == p
    assert find_transcript(tmp_path, "zzz") is None
    assert find_transcript(tmp_path / "nope", "abc") is None


def test_outside_window_and_exclude(tmp_path):
    write(tmp_path, "fresh", "D:\\Git", ["q1"], NOW - 60)
    write(tmp_path, "fresher", "C:\\x", ["q2"], NOW - 5)
    write(tmp_path, "stale", "D:\\Git", ["q3"], NOW - OUTSIDE_SECONDS - 60)
    write(tmp_path, "none", "D:\\Git", [], NOW - 1)
    rows = outside(tmp_path, NOW, set())
    assert [r["id"] for r in rows] == ["fresher", "fresh"]
    assert rows[0]["cwd"] == "C:\\x" and rows[0]["question"] == "q2" and rows[0]["answer"] == "re q2"
    assert set(rows[0]) == {"id", "cwd", "at", "question", "answer"}
    assert [r["id"] for r in outside(tmp_path, NOW, set(), window=10)] == ["fresher"]


def test_outside_ignores_nested_and_excluded(tmp_path):
    write(tmp_path, "keep", "D:\\Git", ["q"], NOW - 1)
    write(tmp_path, "mine", "D:\\Git", ["q"], NOW - 1)
    p = write(tmp_path, "keep", "D:\\Git", ["q"], NOW - 1)
    sub = p.parent / "keep" / "subagents"
    sub.mkdir(parents=True)
    (sub / "x.jsonl").write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    os.utime(sub / "x.jsonl", (NOW - 1, NOW - 1))
    assert [r["id"] for r in outside(tmp_path, NOW, {"mine"})] == ["keep"]
    assert [r["id"] for r in list_conversations(tmp_path, "D:\\Git")].count("x") == 0


def test_list_uses_cache(tmp_path, monkeypatch):
    a = write(tmp_path, "a", "D:\\Git", ["q1"], NOW - 20)
    write(tmp_path, "b", "D:\\Git", ["q2"], NOW - 10)
    calls = []
    real = transcript.history
    monkeypatch.setattr(transcript, "history", lambda p: (calls.append(Path(p).stem), real(p))[1])
    conversations._cache.clear()
    list_conversations(tmp_path, "D:\\Git")
    assert sorted(calls) == ["a", "b"]
    calls.clear()
    list_conversations(tmp_path, "D:\\Git")
    assert calls == []
    with open(a, "a", encoding="utf-8") as f:
        f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "q3"}}) + "\n")
    list_conversations(tmp_path, "D:\\Git")
    assert calls == ["a"]


# ---- v1.0.8: the cache is bounded and forgets files that are gone ----

def test_cache_is_an_lru_with_a_cap(tmp_path, monkeypatch):
    conversations._cache.clear()
    monkeypatch.setattr(conversations, "CACHE_LIMIT", 6)
    for i in range(5):  # 2 entries per file
        write(tmp_path, f"c{i}", "D:\\Git", [f"q{i}"], NOW - i)
    rows = list_conversations(tmp_path, "D:\\Git")
    assert len(rows) == 5  # the cap never changes what is listed
    assert len(conversations._cache) <= 6
    conversations._cache.clear()


def test_recently_used_entries_outlive_idle_ones(tmp_path, monkeypatch):
    conversations._cache.clear()
    monkeypatch.setattr(conversations, "CACHE_LIMIT", 3)
    a, b, c = (write(tmp_path, n, "D:\\Git", ["q"], NOW) for n in "abc")
    st = {p: p.stat() for p in (a, b, c)}
    conversations._cached(a, "x", st[a], lambda p: 1)
    conversations._cached(b, "x", st[b], lambda p: 2)
    conversations._cached(c, "x", st[c], lambda p: 3)
    conversations._cached(a, "x", st[a], lambda p: 99)  # touch a: b is now the oldest
    conversations._cached(tmp_path / "d.jsonl", "x", st[a], lambda p: 4)
    assert (str(a), "x") in conversations._cache and (str(b), "x") not in conversations._cache
    assert len(conversations._cache) == 3
    conversations._cache.clear()


def test_entries_of_deleted_files_are_evicted_on_the_next_listing(tmp_path):
    conversations._cache.clear()
    keep = write(tmp_path, "keep", "D:\\Git", ["q"], NOW)
    gone = write(tmp_path, "gone", "D:\\Git", ["q"], NOW)
    list_conversations(tmp_path, "D:\\Git")
    assert any(k[0] == str(gone) for k in conversations._cache)
    gone.unlink()
    list_conversations(tmp_path, "D:\\Git")
    assert not any(k[0] == str(gone) for k in conversations._cache)
    assert any(k[0] == str(keep) for k in conversations._cache)
    conversations._cache.clear()


def test_outside_listing_evicts_deleted_files_too(tmp_path):
    conversations._cache.clear()
    gone = write(tmp_path, "gone", "D:\\Git", ["q"], NOW - 5)
    outside(tmp_path, NOW, set())
    assert any(k[0] == str(gone) for k in conversations._cache)
    gone.unlink()
    outside(tmp_path, NOW, set())
    assert not any(k[0] == str(gone) for k in conversations._cache)
    conversations._cache.clear()
