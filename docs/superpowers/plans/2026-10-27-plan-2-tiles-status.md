# Plan 2 — Tiles, status and alerts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Several Claude sessions run side by side as project-colored tiles. Each tile shows a live status (Working, Your turn, Needs permission, Idle) driven by hooks, with glowing alerts, a "N waiting" pill, Ctrl+J to jump to the next waiting session, and "+ New session".

**Architecture:**
- The bridge's spool becomes safe to read: writes are locked and parsing tolerates bad lines.
- The Hub tails the spool and runs each event through a pure state machine (`mainframe/status.py`), then pushes `status` messages to the UI.
- The React app becomes a grid of `Tile`s. Each tile wraps the Plan 1 `TerminalPane`.
- S/M/L, pop-out and full screen are **not** in this plan (Plan 3). Every tile shows the full terminal for now.

**Tech Stack:** as in Plan 1. The folder picker uses pywebview `js_api` + `create_file_dialog`.

**Spec:** `docs/superpowers/specs/2026-10-27-mainframe-design.md`, sections 4, 4a, 5 (tile view, status, several sessions per project, alerts) and 5b (your-turn rules, shortcuts, the "N waiting" pill). For the look, use `docs/design/claude-design/preview/Main.html` (open it in a browser).

## Global Constraints

**Carried over from Plan 1:**
- Windows 11, Python ≥3.14.
- Never call `Path.resolve()` on D: paths.
- Never edit `~/.claude/settings.json`.
- Bridge processes always exit 0 and print nothing for hooks.
- WebSocket on 127.0.0.1 with the token.

**Version and git:**
- Version `0.2.0` everywhere: `mainframe/__init__.py`, `pyproject.toml`, `web/package.json` + lockfile root, `web/src/version.ts`, and `tests/test_app.py`. Bump it in Task 1.
- Commit subjects start with `v0.2.0:`.
- Branch `plan-2-tiles`. Tick checkboxes in the same commit as the task.

**Status rules:**
- **The status values are exactly** `starting | working | your_turn | permission | idle`.
- **Pill labels**, copied from the design:

  | Value | Label |
  |---|---|
  | `starting` | Starting… |
  | `working` | Working · 2m 14s |
  | `your_turn` | Your turn · 3m |
  | `permission` | Needs permission |
  | `idle` | Idle · 24m |

- **Status colors:**
  - working = accent `#228be6`
  - your_turn = warn `#ffc078`
  - permission = err `#ff8787`
  - idle and starting = muted `#909296`
- **Alert timing:** a tile in `your_turn` or `permission` glows. It **pulses for 120 s, then stays glowing without pulsing.** `prefers-reduced-motion` turns the pulse off.
- **"Your turn" stays** until the user submits a prompt, clicks into the tile, or presses its dismiss ✕. Then it becomes `idle`.

**Look:**
- **Project colors** are assigned from the folder path by a stable hash into `["#4dabf7","#69db7c","#ffa94d","#da77f2","#ff8787","#3bc9db"]`.
- **Theme:** Comfy Dark tokens as CSS variables in `web/src/theme.css`:
  - page `#1a1b1e`, well `#141517`, card `#25262b`, border `#373a40`
  - text `#c1c2c5`, bright `#e9ecef`, muted `#909296`
  - accent `#228be6`, ok `#69db7c`, warn `#ffc078`, err `#ff8787`

## Review Focus

1. **Two sessions in the same folder.** Each gets its own tile and status, and the names become "Mainframe" and "Mainframe · 2". Test: Task 5 `tileName dedupes same folder`.
2. **A hook event for a session that has already closed, or a sid Mainframe doesn't know** (for example a leftover spool line). It's ignored with no crash. Test: Task 3 `test_status_event_for_unknown_sid_ignored`.
3. **Several hooks writing at once,** or one record over 8 KB (such as a large Stop `last_assistant_message`). Every spool line still parses. Test: Task 1 `test_parallel_appends_never_interleave`.
4. **Claude ends unexpectedly** (crash, or `/exit`). The tile shows "Session ended" and its status stops updating. It must not stay "Working" forever. Test: Task 3 `test_exit_marks_status_ended`.
5. **The UI connection drops** (the hub dies). Every tile shows a visible "Disconnected from Mainframe" notice instead of freezing silently. Test: Task 4 `onDisconnect fires when socket closes`.

---

### Task 1: Version bump and a spool that's safe to read

**Files:**
- Modify: `mainframe/bridge/__init__.py`, `mainframe/bridge/__main__.py`, the version files (Global Constraints)
- Create: `mainframe/spool.py`, `tests/test_spool.py`
- Test: `tests/bridge/test_bridge.py`

**Interfaces:**
- Produces:
  - `class SpoolTailer(path: Path, from_end: bool = True)` with `poll() -> list[dict]`.
    - It returns only complete, parseable new lines, keeping a byte offset.
    - It starts at the end of the file when `from_end`.
    - It resets to 0 if the file shrinks.
  - Bridge appends are serialized with `msvcrt.locking` on `spool.lock`.

- [x] **Step 1: Bump the version to 0.2.0** and update `test_version_is_0_1_1` → `test_version_is_0_2_0`.
- [x] **Step 2: Write failing tests:**
  - `test_parallel_appends_never_interleave`: 8 processes each run `main(["bridge","hook",sid])` 25 times with a 20 KB payload. Every line in `spool.jsonl` parses, and there are 200 lines.
  - `test_tailer_returns_only_new_complete_lines`
  - `test_tailer_skips_bad_json`
  - `test_tailer_starts_at_end`
  - `test_tailer_resets_when_file_shrinks`
  - `test_main_module_exits_zero_without_appdata`: run `python -m mainframe.bridge hook x` as a subprocess with `APPDATA` removed. The exit code is 0.
- [x] **Step 3: Run** `pytest tests/test_spool.py tests/bridge -q`. **Expected:** the new tests fail.
- [x] **Step 4: Implement:**
  - `SpoolTailer`.
  - The locked append, with a 2 s lock wait, logging if the lock can't be taken.
  - Wrap the whole body of `__main__.py` in try/except so it always exits 0.
- [x] **Step 5: Run** the full `pytest -q`. **Expected:** all pass. Commit `v0.2.0: locked spool appends and spool tailer`.

### Task 2: Session status state machine

**Files:**
- Create: `mainframe/status.py`, `tests/test_status.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Status` with fields:
    - `state: str`
    - `since: float` (epoch seconds when it entered this state)
    - `message: str` (Claude's last line, trimmed to 300 characters)
    - `ended: bool = False`
  - `initial(now) -> Status`, which is `starting`.
  - `on_hook(s: Status, event: dict, now: float) -> Status`. Rules, keyed on `event["hook_event_name"]`:
    - `SessionStart` → `idle`
    - `UserPromptSubmit` → `working`
    - `Stop` → `your_turn`, with message from `last_assistant_message`
    - `Notification`:
      - `notification_type == "permission_prompt"` → `permission`, with message from `event["message"]`
      - `idle_prompt` or `agent_needs_input` → `your_turn`
      - other types → unchanged
    - `SessionEnd` → `ended=True`
    - Unknown events → unchanged
    - **The same state doesn't reset `since`.**
  - `on_input(s, data: str, now) -> Status`. In `permission`, any input → `working` (the user answered in the terminal). Otherwise unchanged.
  - `on_focus(s, now) -> Status` and `dismiss(s, now) -> Status`: `your_turn` → `idle`. Otherwise unchanged.
  - `on_exit(s, now) -> Status` → `ended=True`.

- [x] **Step 1: Write failing tests** covering every rule above, one test per rule, with the names matching the rule. These include `test_same_state_keeps_since` and `test_ended_status_ignores_later_hooks`.
- [x] **Step 2: Run** `pytest tests/test_status.py -q`. **Expected:** FAIL.
- [x] **Step 3: Implement** it as pure functions with no I/O.
- [x] **Step 4: Run** `pytest -q`. **Expected:** all pass. Commit `v0.2.0: session status state machine`.

### Task 3: The Hub pushes status; errors carry the sid

**Files:**
- Modify: `mainframe/server/hub.py`, `mainframe/server/protocol.py`, `mainframe/__main__.py`
- Test: `tests/server/test_hub.py`

**Interfaces:**
- Consumes: `SpoolTailer` (Task 1) and `status.*` (Task 2).
- Produces:
  - `Hub(argv_factory, token, env=None, spool: Path | None = None)`. When `spool` is given, a 250 ms poll task applies events whose `sid` it owns.
  - **New server → client messages:**
    - `{"t":"status","sid","state","since","message","ended"}`. It's sent on every change and once right after `spawned`.
    - `{"t":"spawn_failed","req":str,"message":str}`.
  - **New client → server messages:**
    - `{"t":"focus","sid"}`
    - `{"t":"dismiss","sid"}`
    - `spawn` gains `"req":str`, a client request id that's echoed back in `spawned` and `spawn_failed`.
  - **Errors** for input, resize, kill, focus or dismiss on an unknown sid become `{"t":"error","sid":<that sid>,"message":"unknown session"}`.
  - **Missing claude:** a `claude_argv` `FileNotFoundError` now becomes `spawn_failed` with a readable message.
  - **Process exit:** it applies `on_exit` and sends the final `status` before `exit`.
  - `__main__` passes `spool=data_dir()/"spool.jsonl"`.

- [x] **Step 1: Write failing tests:**
  - `test_status_follows_spool_events`: a fake child, plus appending `{"kind":"hook","sid":<sid>,"data":{"hook_event_name":"UserPromptSubmit"}}` to a temp spool. The client receives `status` with `working`.
  - `test_status_event_for_unknown_sid_ignored`
  - `test_input_answers_permission`
  - `test_dismiss_your_turn_goes_idle`
  - `test_exit_marks_status_ended`
  - `test_spawn_failed_carries_req`: the factory raises `FileNotFoundError`.
  - `test_unknown_sid_error_names_sid`
- [x] **Step 2: Run** `pytest tests/server -q`. **Expected:** the new tests fail.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** `pytest -q`. **Expected:** all pass. Commit `v0.2.0: hub pushes session status`.

### Task 4: Client: status, request ids and a disconnect notice

**Files:**
- Modify: `web/src/net/hubClient.ts`, `web/src/net/hubClient.test.ts`, `web/src/TerminalPane.tsx`

**Interfaces:**
- Produces (in `hubClient.ts`):
  - **Status type:** `type SessionStatus = {state: "starting"|"working"|"your_turn"|"permission"|"idle"; since: number; message: string; ended: boolean}`.
  - **Spawning:**
    - `spawn(cwd, cols, rows)` sends a unique `req` and resolves or rejects only on the matching `spawned` or `spawn_failed`.
  - **Listening:**
    - `onStatus(sid, cb: (s: SessionStatus) => void)`
    - `onAnyStatus(cb: (sid, s) => void)`, for the waiting pill
    - `onDisconnect(cb: () => void)`
  - **Commands:** `focus(sid)` and `dismiss(sid)`.
  - **`TerminalPane` changes:**
    - It takes an optional `onSpawned(sid)` prop.
    - It buffers keystrokes typed before `spawned` and flushes them after.
    - It writes `[Disconnected from Mainframe]` in red when the hub disconnects.

- [x] **Step 1: Write failing vitest tests:**
  - `spawn matches its own req when two are in flight`
  - `spawn_failed rejects only the matching request`
  - `status routed to onStatus and onAnyStatus`
  - `onDisconnect fires when socket closes`
- [x] **Step 2: Run** `npx vitest run`. **Expected:** the new tests fail.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** `npx vitest run && npm run build`. **Expected:** pass. Commit `v0.2.0: client status, request ids, disconnect notice`.

### Task 5: Tile grid with status pills and alerts

**Files:**
- Create:
  - `web/src/theme.css`
  - `web/src/tiles/tileModel.ts` + `tileModel.test.ts`
  - `web/src/tiles/Tile.tsx`, `web/src/tiles/Tile.css`
  - `web/src/tiles/StatusPill.tsx`
- Modify: `web/src/App.tsx`, `web/src/index.css`

**Interfaces:**
- Consumes: `HubClient` (Task 4) and `TerminalPane`.
- Produces (in `tileModel.ts`):
  - `projectColor(folder: string): string`. A stable hash, and case-insensitive for Windows paths.
  - `tileName(folder: string, existing: string[]): string`. It uses the basename, then appends " · 2", " · 3"… when the name is already taken.
  - `pillLabel(s: SessionStatus, now: number): string`. It uses the labels from Global Constraints. Durations are `Xs` under 1 min, `Xm Ys` under 10 min, `Xm` under 1 h, and `Xh Ym` after that.
  - `alertLevel(s: SessionStatus, now: number): "none"|"pulse"|"glow"`. `your_turn` or `permission` is `pulse` for 120 s after `since`, then `glow`. Ended is always `none`.
- Tile layout:
  - A header: grip, color square, name, pill, and on the right a dismiss ✕ (only in `your_turn`) and a close ✕ (kills the session).
  - The body is the terminal.
  - The frame uses the project color, as in v7 of the mockup.
  - Clicking the terminal calls `client.focus(sid)`.
  - The grid is CSS grid, `repeat(auto-fit, minmax(560px, 1fr))`.

- [x] **Step 1: Write failing vitest tests:**
  - `projectColor is stable and case-insensitive`
  - `tileName dedupes same folder`
  - `pillLabel formats each state` (one assertion per state, with the exact labels)
  - `alertLevel pulses then glows after 120s`
  - `alertLevel none when ended`
- [x] **Step 2: Run** `npx vitest run`. **Expected:** FAIL.
- [x] **Step 3: Implement** `tileModel.ts`, then `StatusPill`, `Tile` and the grid in `App.tsx`. The first tile opens on the `cwd` from the URL. The pill re-renders once per second.
- [x] **Step 4: Run** `npx vitest run && npm run build`. **Expected:** pass. Commit `v0.2.0: tile grid with status pills and alerts`.

### Task 6: New session, the waiting pill and shortcuts

**Files:**
- Create: `web/src/tiles/waiting.ts` + `waiting.test.ts`, `mainframe/desktop_api.py`, `tests/test_desktop_api.py`
- Modify: `mainframe/__main__.py` (`js_api=DesktopApi(window)`), `web/src/App.tsx`

**Interfaces:**
- Produces:
  - `class DesktopApi` with `pick_folder(self) -> str | None`. It wraps `window.create_file_dialog(FOLDER_DIALOG)`. The dialog function is injectable for tests.
  - In `waiting.ts`:
    - `waitingCount(statuses: Record<string, SessionStatus>): number`, which counts `your_turn` and `permission` and skips ended sessions.
    - `nextWaiting(order: string[], statuses, current: string|null): string|null`, which cycles in tile order starting after `current`.
  - **App shell:**
    - The top bar shows the app name + version, a "N waiting" pill (hidden at 0, red when any session is in `permission`), and "+ New session" (Ctrl+N).
    - Ctrl+J focuses the next waiting tile: it scrolls the tile into view, focuses its terminal and calls `client.focus`.

- [x] **Step 1: Write failing tests:**
  - vitest: `waitingCount ignores ended`, `nextWaiting cycles after current`, `nextWaiting null when none`
  - pytest: `test_pick_folder_returns_first_path`, `test_pick_folder_cancel_returns_none`
- [x] **Step 2: Run** both suites. **Expected:** the new tests fail.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** `pytest -q && cd web && npx vitest run && npm run build`. **Expected:** all pass. Commit `v0.2.0: new session, waiting pill, Ctrl+J/Ctrl+N`.

### Task 7: Acceptance and merge

- [x] **Step 1: Hands-on run with the user.** Run `python -m mainframe D:\Git\Mainframe`, then:
  1. Open 3 sessions with + New, two of them in the same folder. The names, colors and pills are correct.
  2. Send a prompt in one session. The pill reads Working and the timer counts up. When Claude finishes, it reads Your turn and the tile glows and pulses.
  3. Clicking into that tile (or pressing ✕) turns it Idle.
  4. Leave bypass mode and trigger a permission prompt. The tile shows Needs permission in red, and the pill in the top bar turns red. Answering in the terminal turns it back to Working.
  5. Ctrl+J cycles through the waiting tiles.
  6. `/exit` in one tile shows "Session ended", and that tile no longer counts as waiting.
- [x] **Step 2:** Record the results in `docs/spike-results.md` under a "Plan 2 acceptance" heading. Commit `v0.2.0: plan 2 acceptance`.
- [x] **Step 3: Merge** per the D:\Git rules: `git branch -f master plan-2-tiles`, `git switch master`, the full tests, then delete the branch.
