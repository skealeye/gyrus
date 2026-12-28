# Agents (Plan 8) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A spy-icon chip with the number of working agents on each tile and in the top bar; clicking it lists the working agents and background commands with what each is doing now; finished ones drop off.

**Architecture:** A new `mainframe/agents.py` parses Claude Code's agent files (meta, agent transcripts, the session transcript's background launches and `<task-notification>` ends, command output files) into rows, and an `AgentTracker` keeps the live rows per Mainframe tile (sid). The hub feeds it the existing `SubagentStart`/`SubagentStop` hooks, polls file tails (1 s for listed rows, 2 s for Working sessions' transcripts), and pushes `agents{sid, rows}` on change. The frontend adds an `agents/` folder: a pure model, the spy chip and the drop-down list, wired into the tile header (with the ⋯ fold) and the top bar.

**Tech Stack:** Python 3 (asyncio, websockets), React 19 + TypeScript, pytest, vitest.

**Spec:** `docs/superpowers/specs/2026-10-29-agents-design.md` (mockup: `docs/design/prototypes/agents.html`)

## Global Constraints

- No new hooks: never add PreToolUse/PostToolUse (each Python hook costs 0.5–0.8 s).
- Read only: Mainframe never writes to Claude's files; tests use `tmp_path` fixtures, never the real `~/.claude`.
- Unknown or malformed transcript/meta shapes are skipped, never raised; an unreadable step shows "Working…".
- Rows belong to the Mainframe tile (sid), not Claude's session id: `/clear` and `/resume` keep still-running rows; process exit or restart removes all of the tile's rows.
- Polling reads file tails only; with no session Working and no rows listed, nothing is polled. Listed rows: every 1 s. Working sessions' transcripts: every 2 s, plus once when the session stops.
- Copy verbatim: "Agents working · <session name>", "Agents working · every session", "No agents working.", "background command", "workflow", "Thinking…", "Working…", "Agents working in this session", "Agents working in every session", "Agents (N)".
- Phrases: "Reading <file name>", "Editing <file name>", "Running <command, first line>", "Searching for <pattern>", "Searching the web for <query>", "Reading <site>", "Starting an agent: <description>", else the tool name.
- Updates change text in place; only a leaving row animates (slide right + fade, 300 ms). The chip bumps when its number changes. Reduced motion (`html[data-motion="reduced"]`): no pulse, bump, breathe or slide.
- List shows up to 8 rows, then scrolls; the chip number is the full count. Rows oldest first.
- UI wording: never "field" or "sideline"; US spelling.

## Review Focus

1. **An agent that finished while Mainframe missed the stop hook** (hook lost, spool hiccup) must still leave the list → the meta `finished: true` / task notification paths. Task 2 test `test_finished_meta_removes_row`.
2. **`/clear` mid-run:** background work started before it stays listed and still drops off when it ends (its notice lands in the old transcript). Task 2 test `test_rows_survive_session_switch`.
3. **A huge or growing transcript** must not be re-read from the start on each poll (tail by byte offset). Task 1 test `test_scan_reads_from_offset`.
4. **A tile that ends or restarts** clears its rows and its chip at once. Task 3 test `test_exit_clears_agents`.
5. **The list updating every second** must not replay animations or lose scroll position. Task 4 test "merge keeps row identity and order".

---

### Task 1: Agent file parsing

**Files:** Create `mainframe/agents.py`; Test `tests/test_agents.py` (fixtures built in `tmp_path` from real-shaped lines: `agent-<id>.jsonl`, `agent-<id>.meta.json`, a session transcript with `async_launched`, a background Bash result with `backgroundTaskId`, and `<task-notification>` user lines)

**Interfaces — Produces:**
- `phrase(tool_name: str, tool_input: dict) -> str` — §5 of the spec: Read→"Reading <basename>", Edit/Write/MultiEdit/NotebookEdit→"Editing <basename>", Bash/PowerShell→"Running <first line of command>", Grep/Glob→"Searching for <pattern>", WebSearch→"Searching the web for <query>", WebFetch→"Reading <host>", Agent/Task→"Starting an agent: <description>", else the tool name.
- `read_meta(path: Path) -> dict | None` — `{type, description, finished: bool}` from `agentType`, `description`, `finished`.
- `latest_step(path: Path) -> str` — phrase of the last `tool_use` in the last assistant message (tail read); "Thinking…" when the last assistant message has no tool_use or there is none yet; "Working…" if unreadable.
- `scan_session(path: Path, offset: int) -> tuple[list[dict], list[str], int]` — reads from byte `offset` (whole lines only), returns launches `[{id, kind: "agent"|"command"|"workflow", task, output: str|None, at: float}]`, ended ids (from `<task-notification>` `<task-id>` with any status), and the new offset.
- `last_output_line(path: Path) -> str` — last non-empty line of a command's output file (tail read, ANSI stripped), "" if none.
- `agent_files(transcript_path: Path, agent_id: str) -> tuple[Path, Path]` — `<session dir>/subagents/agent-<id>.jsonl` and `.meta.json` (session dir = transcript path without `.jsonl`).

- [x] **Step 1:** Write failing tests: `test_phrase_each_tool`, `test_phrase_unknown_tool_uses_name`, `test_read_meta_finished`, `test_latest_step_last_tool_use`, `test_latest_step_thinking`, `test_latest_step_malformed_is_working`, `test_scan_finds_agent_command_workflow_launches`, `test_scan_finds_notifications`, `test_scan_reads_from_offset` (second call with the returned offset sees only appended lines; a half-written last line is not consumed), `test_last_output_line_strips_ansi`.
- [x] **Step 2:** `.venv/Scripts/python -m pytest tests/test_agents.py -q` → FAIL.
- [x] **Step 3:** Implement (reuse `transcript._lines_reversed` for tail reads).
- [x] **Step 4:** Same command → PASS; full `pytest -q` green.
- [x] **Step 5:** Commit `v0.7.1: Plan 8 task 1: parse agent files` (tick boxes in the same commit).

### Task 2: AgentTracker

**Files:** Modify `mainframe/agents.py`; Test `tests/test_agent_tracker.py`

**Interfaces — Consumes:** Task 1. **Produces:**
- `Row = {id: str, kind: "agent"|"command"|"workflow", task: str, type: str, started: float, now: str}` (`type` = agent type, "background command" or "workflow").
- `AgentTracker(clock: Callable[[], float] = time.time)`:
  - `on_hook(sid: str, data: dict) -> bool` — `SubagentStart` adds an agent row (task/type from meta when present, else `agent_type` or "agent"); `SubagentStop` removes it. Returns whether the sid's rows changed.
  - `watch_transcript(sid: str, path: Path) -> None` — the tile's current session transcript (called on every new transcript path; old paths keep being scanned while they have open rows).
  - `poll(working: set[str]) -> set[str]` — scans transcripts of sids in `working` (and old transcripts with open rows) for launches/ends, refreshes `now` for every row (agents: `latest_step`; commands: `last_output_line`), removes rows whose meta says finished; returns sids whose rows changed.
  - `rows(sid) -> list[Row]` oldest first; `clear(sid) -> bool`.
  - `has_rows() -> bool`.
- [x] **Step 1:** Failing tests: `test_start_stop_hooks`, `test_meta_fills_description_and_type`, `test_background_command_launch_and_end`, `test_workflow_is_one_row`, `test_finished_meta_removes_row`, `test_rows_survive_session_switch` (new transcript watched, old one's notification still ends the row), `test_now_refreshes`, `test_clear`, `test_poll_reports_only_changed_sids`.
- [x] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** PASS; full suite green.
- [x] **Step 5:** Commit `v0.7.1: Plan 8 task 2: agent tracker`.

### Task 3: Hub wiring and client

**Files:** Modify `mainframe/server/hub.py`, `web/src/net/hubClient.ts` (+ test); Test `tests/server/test_hub_agents.py`

**Interfaces — Consumes:** Task 2. **Produces:**
- Hub owns one `AgentTracker`; `_on_record` passes hooks to `on_hook`; `_note_ids` calls `watch_transcript` on every new transcript path; a poll task runs every 1 s while `has_rows()` or any session is Working (a working session's transcript is scanned every 2nd tick), plus one scan on `Stop`; the poll runs on `asyncio.to_thread`.
- Hub → client `agents{sid, rows: Row[]}` on every change for that sid; on process exit and on restart (`_restart`), `clear` and send empty rows.
- `HubClient.onAgents(cb: (sid: string, rows: AgentRow[]) => void): () => void`; type `AgentRow = {id, kind, task, type, started, now}`.
- [x] **Step 1:** Failing tests (existing hub test helpers, tmp spool and tmp transcript files): `test_subagent_hooks_send_agents`, `test_background_command_appears_while_working`, `test_exit_clears_agents`, `test_no_poll_when_idle` (tracker poll not called with no rows and nothing working).
- [x] **Step 2:** Run → FAIL. **Step 3:** Implement hub + client (vitest for `onAgents`).
- [x] **Step 4:** Full pytest and vitest green.
- [x] **Step 5:** Commit `v0.7.1: Plan 8 task 3: hub sends agents`.

### Task 4: Frontend model

**Files:** Create `web/src/agents/model.ts` (+ `model.test.ts`)

**Interfaces — Produces:**
- `durationText(seconds: number) -> string` — "44s", "5m 16s", "1h 02m".
- `allRows(bySid: Record<string, AgentRow[]>, order: string[]) -> { sid: string; row: AgentRow }[]` — every session's rows, oldest first by `started`.
- `merge(prev: AgentRow[], next: AgentRow[]) -> { rows: AgentRow[]; leaving: AgentRow[] }` — keeps the order of rows still present, appends new ones, reports removed ones (for the leave animation).
- `listTitle(name: string | null) -> string` — "Agents working · <name>" / "Agents working · every session".
- `MAX_VISIBLE = 8`.
- [x] **Step 1:** Failing tests: "durationText", "allRows orders oldest first across sessions", "merge keeps row identity and order", "merge reports leaving rows", "listTitle".
- [x] **Step 2:** `npm --prefix web test -- --run agents` → FAIL. **Step 3:** Implement. **Step 4:** PASS.
- [x] **Step 5:** Commit `v0.7.1: Plan 8 task 4: agents model`.

### Task 5: Chip, list and wiring

**Files:** Create `web/src/agents/SpyIcon.tsx`, `web/src/agents/AgentChip.tsx`, `web/src/agents/AgentList.tsx`, `web/src/agents/agents.css`; Modify `web/src/App.tsx`, `web/src/tiles/Tile.tsx`, `web/src/tiles/headerFit.ts` (+ test), `web/src/tiles/HeadMenu.tsx` if needed

**Interfaces — Consumes:** Task 3 `onAgents`, Task 4 model. **Behavior (spec §3–§5, mockup):**
- `SpyIcon` — inline SVG (hat, glasses, collar), `currentColor`, from the mockup's symbol.
- `AgentChip({count, title, onClick})` — hidden at 0; pulse dot; bump on count change; reduced motion respected.
- `AgentList({title, rows, sessions?, onRow?, onClose})` — drops under its anchor; Esc/outside click/chip again closes; one list open app-wide; rows show dot (round green agent / square blue command and workflow, breathing), task (with colored session name in the all-sessions list), type, ticking `durationText`, "› now" line; text updates in place; leaving rows slide out 300 ms; "No agents working." when empty; max 8 rows visible then scroll.
- Tile header: chip next to the status pill, title "Agents working in this session". `headerFit`: new `HeadButtonId` "agents" folded early-but-not-first (after "pin", before "mode"); folded, the ⋯ menu shows "Agents (N)" opening the same list.
- Top bar: chip left of Catch up, title "Agents working in every session"; row click focuses that session (promote if minimized, as Catch up's Open does) and closes the list.
- [x] **Step 1:** Failing vitest for `headerFit` (agents id folds in the given order) and any pure helper you add (e.g. bump decision).
- [x] **Step 2:** Run → FAIL. **Step 3:** Implement and wire. **Step 4:** Full vitest, build and pytest green.
- [x] **Step 5:** Commit `v0.7.1: Plan 8 task 5: agent chip and list`.

### Task 6: Version and acceptance prep

**Files:** `mainframe/__init__.py`, `pyproject.toml`, `web/package.json`, `web/package-lock.json` (top two entries), `web/src/version.ts`, `tests/test_app.py`, `docs/spike-results.md`

- [x] **Step 1:** Bump to `0.8.0`; all suites and the build green.
- [x] **Step 2:** Add "Plan 8 acceptance (agents), 2026-10-29" to `docs/spike-results.md`, status "pending user": chip count on tile and top bar; list shows task, type, time, doing-now; background command row; finished rows slide off; chip hides at 0; /clear keeps background rows; narrow tile folds into ⋯ "Agents (N)"; top-bar row click jumps to the session; no flicker or re-animation while updating.
- [x] **Step 3:** Commit `v0.8.0: Plan 8 agents ready for acceptance`.
