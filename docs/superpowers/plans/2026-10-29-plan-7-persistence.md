# Persistence (Plan 7) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sessions survive closing and reopening Mainframe, closing asks keep-or-close-all (warning about working sessions), outside Claude sessions can be brought in, and earlier conversations in a folder can be resumed from New session.

**Architecture:** The hub is the single writer of a restore file (`sessions.json`): the frontend sends a placement snapshot over the websocket, and the hub merges it with what only it knows (Claude session id, model, effort, verbose) and saves atomically, debounced, on every change. A new `conversations.py` lists transcripts under `~/.claude/projects` per folder and finds recent ones Mainframe didn't run (a `ran.json` log of every conversation id Mainframe ran). Launch, window close and single-instance handoff live in `__main__.py`, `desktop_api.py` and a new `instance.py`; the frontend gains a `persist/` folder for restore, the close dialog and the resume list.

**Tech Stack:** Python 3 (pywebview, websockets, pywinpty), React 19 + TypeScript (Vite), pytest, vitest.

**Spec:** `docs/superpowers/specs/2026-10-29-persistence-design.md` (mockup: `docs/design/prototypes/persistence.html`)

## Global Constraints

- UI wording: plain words, never "field" or "sideline"; US spelling.
- Dialogs animate only when they open: clicking an option or a row inside never replays an animation ("no bouncing when clicking").
- Reduced motion (`html[data-motion="reduced"]`): no pop, fade or rise.
- Restore always uses `--resume <claude id>`, never `--continue`.
- Only Claude processes Mainframe started are ever stopped; outside sessions are only read.
- Every save is atomic (temp file + `os.replace`); a file that exists but can't be read is never overwritten (same rule as `LayoutStore`).
- Never resolve() paths (mapped drives can be network shares); compare folders with `os.path.normcase`.
- Tests never touch the user's real `%APPDATA%\Mainframe`, `~/.claude` or transcripts: every store and scanner takes its path as a parameter.
- Copy strings fixed by the spec (use verbatim): "Close Mainframe?", "Keep them for next time", "They reopen where you left off, in the same layout.", "Close all sessions", "Next time starts empty. You can still resume any of them from New session.", "Remember my choice", "Closing stops them partway through. Their conversations are saved; the unfinished reply is lost.", "Close anyway", "Resuming conversation…", "Can't reopen this session", "Remove tile", "Pick another folder", "Picked up N of M sessions from last time", "Picked up N sessions from last time", "Started fresh, as you chose on close", "Ask me again on close", "Running outside Mainframe", "in another window", "Bring into Mainframe", "Opened in Mainframe. Close the old cmd window, so the two don't both add to this conversation.", "+ New conversation", "Earlier conversations in this folder", "Last:", "OPEN", "RUNNING OUTSIDE", "Go to its tile", "Resume", "Start", "Close the old window after it opens here.", "Search questions", "Show more".
- Constants: outside window `OUTSIDE_SECONDS = 900`; picker page `PAGE = 20`; ran log keeps `RAN_LIMIT = 1000` ids; close fallback `CLOSE_FALLBACK_SECONDS = 3`; restore toast auto-close `8000` ms.

## Review Focus

1. **A snapshot sent before the restore file was read** (the first tile mounting) must never overwrite last time's sessions with an empty list. → Task 3 test `test_no_write_before_enabled`, Task 6 test "no snapshot before restore resolves".
2. **Two sessions in one folder** must each come back on their own conversation. → Task 3 test `test_resume_spawn_uses_given_id`, Task 6 test "two tiles in one folder keep their own ids".
3. **A saved slot that no longer exists** (layout changed, window smaller, slot too small) lands the session like a new one instead of losing it. → Task 6 test "out-of-range or too-small slot lands normally".
4. **The frontend never answers the close request** (crashed page) — the window must still close. → Task 5 test `test_close_falls_back_when_ui_silent`.
5. **Subagent transcripts, huge transcripts and Mainframe's own sessions** must not appear as running outside, and listing must not stall on a large file. → Task 2 tests `test_outside_ignores_nested_and_excluded`, `test_list_uses_cache`.

---

### Task 1: Restore file, ran log and close preference stores

**Files:**
- Create: `mainframe/sessions.py`
- Test: `tests/test_sessions.py`

**Interfaces:**
- Produces:
  - `SessionStore(path: Path)` with `load() -> dict` → `{"sessions": list[dict]}` (missing/corrupt → empty list; exists-but-unreadable → raises `OSError`) and `save(sessions: list[dict]) -> None` (atomic; raises `OSError` and leaves the file when the write fails or the existing file can't be read).
  - Session record (cleaned on load and save; bad entries dropped): `{"cwd": str, "name": str, "claudeId": str|None, "model": str|None, "effort": str|None, "verbose": bool, "slot": int|None, "minimized": bool, "pinned": bool}`. List order = restore order.
  - `RanLog(path: Path, limit: int = RAN_LIMIT)` with `add(cid: str) -> None` (moves to newest, trims to limit, atomic) and `ids() -> set[str]` (unreadable → empty set).
  - `AppPrefs(path: Path)` with `on_close() -> str` (`"ask" | "keep" | "close"`, default `"ask"`) and `set_on_close(v: str) -> None` (unknown values ignored).
  - Constants `RAN_LIMIT = 1000`.

- [x] **Step 1: Write failing tests** in `tests/test_sessions.py` (all on `tmp_path`): `test_missing_file_loads_empty`, `test_round_trip_keeps_order_and_fields`, `test_bad_records_dropped` (non-str cwd, slot "x", extra keys stripped), `test_corrupt_json_loads_empty`, `test_unreadable_raises_and_save_refuses` (simulate with a directory at the path or by patching `Path.read_text` to raise `PermissionError`; `save` must raise and the original bytes stay), `test_save_is_atomic` (no `.tmp` left behind), `test_ran_log_trims_and_moves_to_newest` (limit 3), `test_prefs_default_ask_and_ignores_unknown`.
- [x] **Step 2:** Run `.venv/Scripts/python -m pytest tests/test_sessions.py -q` → FAIL (module missing).
- [x] **Step 3:** Implement `mainframe/sessions.py`, modeled on `LayoutStore` in `mainframe/layouts.py` (thread lock, same unreadable rule). Files used by later tasks: `sessions.json`, `ran.json`, `app.json` under `data_dir()`.
- [x] **Step 4:** Run the same command → PASS; then full `pytest -q` → green.
- [x] **Step 5:** Commit `v0.6.3: Plan 7 task 1: session, ran and prefs stores` (tick this task's boxes in the same commit).

### Task 2: Transcript discovery (per folder and running outside)

**Files:**
- Create: `mainframe/conversations.py`
- Test: `tests/test_conversations.py` (fixtures built in `tmp_path`, written in the format `tests/fixtures` already uses for `test_transcript.py`)

**Interfaces:**
- Consumes: `mainframe.transcript.summary`, `history`, `Exchange`.
- Produces:
  - `OUTSIDE_SECONDS = 900`
  - `folder_slug(cwd: str) -> str` — Claude's directory name: every character that isn't `[A-Za-z0-9]` becomes `-` (`D:\Git` → `D--Git`).
  - `transcript_cwd(path: Path) -> str | None` — the `cwd` field of the first record that has one.
  - `find_transcript(root: Path, cid: str) -> Path | None` — `root/*/<cid>.jsonl`.
  - `list_conversations(root: Path, cwd: str) -> list[dict]` — top-level `*.jsonl` in `root/folder_slug(cwd)` whose `transcript_cwd` matches `cwd` by normcase, newest first, each `{"id", "first", "last", "at", "count", "questions": list[str]}` (`first` = oldest question in the latest 200, `questions` = all of them, oldest first); files with no question are skipped.
  - `outside(root: Path, now: float, exclude: set[str], window: float = OUTSIDE_SECONDS) -> list[dict]` — top-level `root/*/*.jsonl` modified within `window`, id not in `exclude`, with a question; each `{"id", "cwd", "at", "question", "answer"}`, newest first.
  - Results are cached per file by `(mtime_ns, size)`; an unchanged file is not re-read.

- [x] **Step 1: Write failing tests:** `test_folder_slug` (`D:\Git` → `D--Git`, `C:\Users\a.b` → `C--Users-a-b`), `test_list_filters_by_cwd_and_orders_newest_first`, `test_list_skips_questionless`, `test_find_transcript`, `test_outside_window_and_exclude`, `test_outside_ignores_nested_and_excluded` (a `<id>/subagents/x.jsonl` file and an excluded id don't appear), `test_list_uses_cache` (patch `transcript.history` call count: second call on unchanged files reads nothing; touching a file re-reads only it).
- [x] **Step 2:** Run `pytest tests/test_conversations.py -q` → FAIL.
- [x] **Step 3:** Implement; set file mtimes in tests with `os.utime`.
- [x] **Step 4:** Run → PASS; full `pytest -q` green.
- [x] **Step 5:** Commit `v0.6.3: Plan 7 task 2: list and detect conversations`.

### Task 3: Hub — resume spawns, restore file writer, conversation queries

**Files:**
- Modify: `mainframe/server/hub.py` (`__init__`, `_dispatch`, `_note_ids`, stats/controls change points, `close`), `mainframe/server/protocol.py` if message names are listed there
- Modify: `web/src/net/hubClient.ts` (+ `hubClient.test.ts`)
- Test: `tests/server/test_hub_persist.py`

**Interfaces:**
- Consumes: Task 1 stores, Task 2 functions.
- Produces (websocket, client → hub):
  - `spawn` gains optional `resume: str` (a Claude id), `model`, `effort`, `verbose: bool`. Before starting: folder not a directory → `spawn_failed{req, reason:"folder", message}`; `resume` given but `find_transcript` is None → `spawn_failed{req, reason:"conversation", message}`. With `resume`, `_claude_ids[sid]` is set immediately and the id goes into the ran log. `"continue"` keeps working as before.
  - `snapshot{enabled: bool, sessions: [{sid, name, slot, minimized, pinned}]}` — the hub stores the latest; while `enabled` is false or no snapshot has come, it never writes. With `enabled`, it writes `SessionStore.save` (via `asyncio.to_thread`, debounced 300 ms) merging each sid's `cwd`, `claudeId`, `model` (`stats.model_id`), `effort`, `verbose`. It re-saves when any of those change for a sid in the snapshot. Sids unknown to the hub are dropped.
  - `conversations{req, cwd}` → `conversations{req, items}`: Task 2's rows plus `tag: "open"|"outside"|null` and `sid` for open ones (open = id in live `_claude_ids`; outside = modified within `OUTSIDE_SECONDS` and not in the ran log or live ids).
  - `outside{req}` → `outside{req, items}`: Task 2's `outside()` excluding live ids and the ran log.
  - Hub → client: `ids{sid, claudeId}` whenever a sid's Claude id is learned or changes.
  - Hub constructor gains `sessions: SessionStore | None`, `ran: RanLog | None`, `claude_root: Path` (default `~/.claude/projects`).
  - `hubClient.ts`: `spawn(cwd, cols, rows, resume?: "continue" | { id: string; model?: string; effort?: string; verbose?: boolean })` rejecting with `{reason, message}` on `spawn_failed`; `snapshot(enabled, sessions)`; `conversations(cwd): Promise<ConversationRow[]>`; `outside(): Promise<OutsideRow[]>`; `onIds(cb: (sid, claudeId) => void)`. Types `ConversationRow = {id, first, last, at, count, questions: string[], tag: "open"|"outside"|null, sid?: string}`, `OutsideRow = {id, cwd, at, question, answer}`.
- Ran log: the hub adds every Claude id it learns (`_note_ids`) and every resume id.

- [x] **Step 1: Write failing pytest tests** using the existing hub test helpers (fake argv factory, tmp stores, tmp `claude_root`): `test_resume_spawn_uses_given_id` (argv has `--resume <id>`, two spawns in one folder get their own ids), `test_spawn_failed_reasons` (missing folder, missing transcript), `test_no_write_before_enabled` (spawn + `ids` learned + `snapshot{enabled:false}` → file untouched), `test_snapshot_merges_and_saves`, `test_resave_on_model_change`, `test_conversations_tags_open_and_outside`, `test_outside_excludes_ran_and_live`, `test_ids_message_sent`.
- [x] **Step 2:** Run `pytest tests/server/test_hub_persist.py -q` → FAIL.
- [x] **Step 3:** Implement in the hub (reads of transcripts on `asyncio.to_thread` / retained tasks, as `_send_exchanges` does) and the client methods.
- [x] **Step 4:** Write vitest cases in `hubClient.test.ts` (spawn with resume object sends the fields; `spawn_failed` rejects with reason; `conversations`/`outside` resolve by `req`; `onIds`), run `npm --prefix web test -- --run` → green; full `pytest -q` green.
- [x] **Step 5:** Commit `v0.6.3: Plan 7 task 3: hub resume, restore file and conversation queries`.

### Task 4: Single instance and folder handoff

**Files:**
- Create: `mainframe/instance.py`
- Modify: `mainframe/__main__.py`, `mainframe/server/hub.py` (`open_folder` message)
- Test: `tests/test_instance.py`, add to `tests/server/test_hub_persist.py`

**Interfaces:**
- Produces:
  - `write_instance(path: Path, port: int, token: str, pid: int) -> None`, `read_instance(path: Path) -> dict | None`, `clear_instance(path: Path, pid: int) -> None` (only removes it if the pid matches).
  - `hand_off(info: dict, folder: str | None, timeout: float = 2.0) -> bool` — connects to `ws://127.0.0.1:<port>/?token=<token>`, sends `{"t":"open_folder","cwd":folder}` (folder None = just come to the front), waits for `{"t":"open_folder_ok"}`; any failure → False.
  - Hub: `open_folder{cwd}` from any authenticated connection → replies `open_folder_ok`, forwards `open_folder{cwd}` to every other connection, and calls `on_front()` (constructor callback).
  - `__main__`: if `read_instance` works and `hand_off` succeeds, exit 0 without opening a window. Otherwise start as today, write the instance file after the hub serves, clear it on exit. The page URL gains `explicit=1` when a folder argument was given. `on_front` restores and shows the window.
- [x] **Step 1: Write failing tests:** `test_instance_round_trip_and_clear_only_own_pid`, `test_hand_off_false_when_nothing_listens`, `test_hand_off_true_against_hub` (real hub on port 0), hub test `test_open_folder_forwarded_to_other_connections`.
- [x] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS; full `pytest -q` green.
- [x] **Step 5:** Commit `v0.6.3: Plan 7 task 4: single instance handoff`.

### Task 5: Window close interception and desktop API

**Files:**
- Modify: `mainframe/desktop_api.py`, `mainframe/__main__.py`
- Test: `tests/test_desktop_api.py`

**Interfaces:**
- Consumes: Task 1 `SessionStore`, `AppPrefs`.
- Produces (JS-callable via `window.pywebview.api`):
  - `restore_state() -> dict` → `{"sessions": [...]}` or `{"unreadable": True}`.
  - `close_prefs() -> str` / `set_close_prefs(v: str) -> str`.
  - `close_ack() -> None` — the page has shown (or decided to skip) the close dialog; cancels the fallback.
  - `quit() -> None` — marks quitting and destroys the window.
  - Python side: `DesktopApi.on_closing() -> bool` (bound to `window.events.closing`): when quitting, return True; otherwise call `evaluate_js("window.__mainframeClose && window.__mainframeClose()")`, start a `CLOSE_FALLBACK_SECONDS = 3` timer that calls `quit()` unless `close_ack` arrives, and return False. With no sessions the page calls `quit()` straight away.
- [x] **Step 1: Write failing tests** with a fake window (records `evaluate_js`, `destroy`) and an injectable timer: `test_closing_asks_page_and_cancels`, `test_close_ack_cancels_fallback`, `test_close_falls_back_when_ui_silent`, `test_quit_allows_close`, `test_restore_state_unreadable`, `test_close_prefs_round_trip`.
- [x] **Step 2:** Run `pytest tests/test_desktop_api.py -q` → FAIL. **Step 3:** Implement; wire `window.events.closing` in `__main__` (keep `closed` → `hub.close()`). **Step 4:** PASS; full suite green.
- [x] **Step 5:** Commit `v0.6.3: Plan 7 task 5: close interception and restore api`.

### Task 6: Frontend restore on launch and snapshots

**Files:**
- Create: `web/src/persist/restore.ts` (+ `restore.test.ts`), `web/src/persist/persist.css`
- Modify: `web/src/App.tsx`, `web/src/TerminalPane.tsx`, `web/src/tiles/Tile.tsx`, `web/src/field/useField.ts` if placement seeding needs a hook

**Interfaces:**
- Consumes: Task 3 client (`spawn` resume object, `snapshot`, `onIds`, `spawn_failed` reasons), Task 4 `open_folder` push and `explicit` query param, Task 5 `restore_state`.
- Produces:
  - `type SavedSession` (Task 1 record shape).
  - `planRestore(saved: SavedSession[], launch: { cwd: string; explicit: boolean }) -> { tiles: { key: number; cwd: string; name: string; resume: SavedSession | null }[]; open: { key: number; slot: number | null }[]; minimized: number[]; pinned: number[]; focus: number | null; openNewIn: string | null }` — keys 0..n-1 in saved order; `openNewIn` = `launch.cwd` when (explicit and no restored session in that folder) or (nothing saved); `focus` = the first restored session in `launch.cwd` when explicit, else the first open one.
  - `seatRestored(p: Placement, open: {key, slot}[], slotCount: number) -> Placement` — each session goes to its saved slot when that slot exists, is free and isn't too small; otherwise it lands like a new session (`land`).
  - `snapshotOf(tiles, placement, sidByKey, names) -> {sid, name, slot, minimized, pinned}[]`.
  - `restoreMessage(restored: number, total: number, remembered: "ask"|"keep"|"close", unreadable = false) -> { text: string; askAgain: boolean } | null`.
- Behavior (spec §4): until `restore_state` resolves, no tile mounts and no snapshot is sent; with no desktop api (plain browser), start as today. Unreadable → retry 3 times, 1 s apart, then start fresh with `snapshot{enabled:false}` for the whole run, and the restore message says "Couldn't read last time's sessions. They're kept, and this run won't be saved." Restored tiles spawn with their resume object (a record without `claudeId` spawns fresh); while spawning, the terminal area shows "Resuming conversation…". `spawn_failed` with a reason on a restored tile → gray "Can't reopen this session" tile with the reason and **Remove tile** / **Pick another folder** (opens New session). Snapshot sent (enabled) after every tile, placement, pin, name or sid change. Restored sessions are seeded as looked-at (not NEW). `open_folder{cwd}` from the hub → focus an existing tile in that folder (promote if minimized) or open a new session there. The restore message ("Picked up …", or "Started fresh, as you chose on close" when the remembered choice is close) shows bottom-right for 8000 ms with OK, plus **Ask me again on close** when a choice is remembered (calls `set_close_prefs("ask")`).
- [x] **Step 1: Write failing vitest tests** in `restore.test.ts`: "keys follow saved order", "explicit launch focuses a restored session in that folder", "explicit launch in a new folder opens one there", "nothing saved opens launch folder", "two tiles in one folder keep their own ids", "out-of-range or too-small slot lands normally", "minimized and pinned carried over", "snapshotOf marks minimized and pinned", "restoreMessage variants" (all, partial, close remembered, ask, unreadable).
- [x] **Step 2:** Run `npm --prefix web test -- --run restore` → FAIL. **Step 3:** Implement the pure module, then wire App/TerminalPane/Tile ("no snapshot before restore resolves" is enforced in App by an `enabled` ref; cover the decision in a pure helper `shouldSnapshot(restoreDone, unreadable)` with its own test).
- [x] **Step 4:** Full `npm --prefix web test -- --run` and `npm --prefix web run build` green; full `pytest -q` green.
- [x] **Step 5:** Commit `v0.6.3: Plan 7 task 6: restore sessions on launch`.

### Task 7: Close dialog

**Files:**
- Create: `web/src/persist/CloseDialog.tsx`, `web/src/persist/closeModel.ts` (+ `closeModel.test.ts`)
- Modify: `web/src/App.tsx`, `web/src/persist/persist.css`

**Interfaces:**
- Consumes: Task 5 `close_prefs`, `set_close_prefs`, `close_ack`, `quit`; Task 3 `snapshot`.
- Produces:
  - `closeAction(sessions: number, working: { name: string; color: string; doing: string }[], remembered: "ask"|"keep"|"close") -> { kind: "quit"; keep: boolean } | { kind: "ask"; working: ...; defaultChoice: "keep"|"close" }` — no sessions → quit; remembered and nobody working → quit with that choice; else ask (default = remembered choice, or keep).
  - `window.__mainframeClose` set by App: calls `close_ack()`, then quits or opens the dialog.
  - Quitting with "close all" sends `snapshot{enabled:true, sessions:[]}` and waits for the hub's save (add `snapshot` ack `saved` or call `quit` after the client's send flushes; the hub flushes a pending debounced save immediately on an empty list) before `quit()`. Keep → flush the pending save, then `quit()`.
  - Dialog per spec §3 and the mockup: two options, Remember my choice (saves via `set_close_prefs` only when confirmed), working box, "Close anyway" in red when working, Cancel / Esc / outside click cancel. Opening animation runs once; selection changes don't re-animate.
- [x] **Step 1: Write failing tests** in `closeModel.test.ts`: "no sessions quits", "remembered keep skips dialog", "remembered close skips dialog", "working forces dialog even when remembered", "default choice follows remembered".
- [x] **Step 2:** Run → FAIL. **Step 3:** Implement model, dialog and the hub flush (add pytest `test_empty_snapshot_saves_immediately` to `tests/server/test_hub_persist.py`). **Step 4:** All suites + build green.
- [x] **Step 5:** Commit `v0.6.3: Plan 7 task 7: close dialog`.

### Task 8: Resume earlier conversations in New session

**Files:**
- Create: `web/src/picker/conversationsModel.ts` (+ `conversationsModel.test.ts`), `web/src/picker/Conversations.tsx`
- Modify: `web/src/picker/FolderPicker.tsx`, `web/src/picker/FolderPicker.css`, `web/src/App.tsx`

**Interfaces:**
- Consumes: Task 3 `conversations(cwd)`; App's existing new-session, focus/promote functions.
- Produces:
  - `actionLabel(row: ConversationRow | null) -> "Start" | "Go to its tile" | "Bring into Mainframe" | "Resume"` (null = New conversation).
  - `filterRows(rows, q) -> { row, ranges: { first: Range[]; last: Range[] } }[]` — matches any question text (case-insensitive), highlights in first/last; reuse `findRanges` from `catchup/model.ts`.
  - `page(rows, shown: number) -> { rows, more: boolean }` with `PAGE = 20`.
- Behavior (spec §6, mockup scene 4): after a folder is chosen, the picker shows "+ New conversation" (selected) and, when rows exist, "Earlier conversations in this folder" with Search questions and Show more; Enter/confirm runs the action; Go to its tile focuses (promotes) the tile; Resume/Bring in opens a tile spawning with `{id}`; RUNNING OUTSIDE shows the footer reminder. Rows load after the folder is chosen with the list area showing a spinner; a hub failure shows only "+ New conversation". Keyboard: arrows move selection, Enter confirms, Esc closes. No re-animation on selection.
- [x] **Step 1: Write failing tests** for the three model functions (labels for each tag, filter matching a middle question, highlight ranges, paging 20/40/more=false).
- [x] **Step 2:** Run → FAIL. **Step 3:** Implement and wire. **Step 4:** All suites + build green.
- [x] **Step 5:** Commit `v0.6.3: Plan 7 task 8: resume earlier conversations`.

### Task 9: Catch up — running outside Mainframe

**Files:**
- Modify: `web/src/catchup/CatchUp.tsx`, `web/src/catchup/cards.ts` (+ `cards.test.ts`), `web/src/catchup/model.ts` (+ `model.test.ts`), `web/src/catchup/catchup.css`, `web/src/App.tsx`

**Interfaces:**
- Consumes: Task 3 `outside()`, App's spawn-with-resume path from Task 8.
- Produces:
  - `headerText(sessions, needYou, changed, outside: number)` — appends " · N running outside Mainframe" when outside > 0.
  - `matchOutside(filter: string, row: OutsideRow, name: string) -> Match` — name, folder, question and answer.
  - Outside cards (spec §5, mockup scene 3): dashed, project color and name from the folder, "in another window", ago, folder path, You / Claude lines, **Bring into Mainframe** → spawns `{id}` and the card shows the reminder until Catch up closes. The group is fetched when Catch up opens (cards appear when it arrives, without delaying the rest). Keyboard selection includes outside cards; Enter on one = Bring into Mainframe.
- [x] **Step 1: Write failing tests:** headerText with/without outside, matchOutside fields.
- [x] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** All suites + build green.
- [x] **Step 5:** Commit `v0.6.3: Plan 7 task 9: outside sessions in Catch up`.

### Task 10: Version, docs and acceptance prep

**Files:**
- Modify: `mainframe/__init__.py`, `web/package.json`, `web/package-lock.json` (top two entries), `web/src/version.ts`, `tests/test_app.py`, `docs/spike-results.md`, `docs/followups.md`

- [x] **Step 1:** Bump to `0.7.0` everywhere the version lives; run `pytest -q` and `npm --prefix web test -- --run` → green; `npm --prefix web run build` → OK.
- [x] **Step 2:** Add a "Plan 7 acceptance" table to `docs/spike-results.md` (rows: reopen restores layout and conversations; minimized stay minimized; missing folder tile; close dialog keep/close all/remember/working warning; Ask me again on close; second launch hands off; outside card bring-in + reminder; picker resume/open/outside tags and search) with status "pending user".
- [x] **Step 3:** Commit `v0.7.0: Plan 7 persistence ready for acceptance`.
