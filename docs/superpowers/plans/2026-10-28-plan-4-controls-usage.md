# Plan 4: Controls and Usage Meters Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every L tile gets a controls row: Model, Thinking and Verbose dropdowns plus token and context stats. It also gets an input row with a green Send button and a Cancel button, a working satellite (remote) toggle saved per project, and the top bar's 5-hour and weekly limit meters.

**Architecture:**
- Every number comes from the status-line JSON that each session already writes to the spool (`kind: "status"`). This is the same source OldApp uses: no HTTP and no OAuth token.
- A pure `usage` module turns a status record into per-session stats and global limits. The hub sends `stats` to the tile's owner, broadcasts `limits`, and saves the last limits so the meters show at startup.
- A pure `controls` module turns a control change into keystrokes. It holds slash commands as pending until the session is idle and its draft is empty.

**Tech Stack:** the same as Plans 1–3: Python 3.14, websockets, pytest; React 19, vitest.

**Spec:** `docs/superpowers/specs/2026-10-27-mainframe-design.md` (sections 4a, 5, 5b and 6.8). The look comes from `docs/design/claude-design-summary.md` (title bar, L tile).

## Global Constraints

- **Version.** Bump to **0.4.0** in `mainframe/__init__.py`, `web/package.json` (and its lock) and `web/src/version.ts`, and update the version test. Commit subjects start with `v0.4.0: `.
- **Status-line fields** (verified against a real spool record on 2026-10-28):
  - `rate_limits.five_hour` and `rate_limits.seven_day`, each `{used_percentage, resets_at}` (Unix seconds). They are present only for Pro and Max, and only after the first API response.
  - `model.{id, display_name}`
  - `effort.level`
  - `context_window.{total_input_tokens, total_output_tokens, context_window_size, used_percentage}` (`used_percentage` may be null)
  - `cost.total_cost_usd`
  - Anything missing or of the wrong type is shown as "—", never guessed.
- **Control keystrokes:**
  - Model: `/model <opus|sonnet|haiku>\r`
  - Thinking: `/effort <low|medium|high|xhigh|max>\r`
  - Remote: `/remote-control\r` (it toggles)
  - Verbose: Ctrl+O (`\x0f`)
  - Cancel: Esc (`\x1b`)
- **Slash-command rule:**
  - A slash command is typed only when the session state is `idle` or `your_turn` **and** its draft is empty.
  - Otherwise the change is held as **pending** and shown as such on the control.
  - Verbose and Cancel are sent immediately.
- **Draft tracking (builder's call):**
  - The hub counts the draft as non-empty once printable input arrives.
  - The draft resets after `\r` or Ctrl+C (`\x03`). A lone Esc doesn't reset it (final-review ruling: Claude Code needs two Esc to clear typed text).
  - Backspace isn't counted, so a typed-then-erased draft stays "non-empty" until Enter or Ctrl+C. That is the safe direction.
- **Limits:**
  - The latest record (by `at`) wins.
  - It is **stale** after 10 minutes (shown dimmed, and "as of" says how old it is).
  - Once `resets_at` is in the past, the meter shows "reset" and no percentage.
  - The bar uses the warn color from 81%.
  - The last limits are saved to `%APPDATA%\Mainframe\limits.json`.
- **Stats line:** `58.2k in · 9.4k out · context 34% · ≈3% of 5h`. The tooltip adds the model id and `$x.xx API-equivalent`.
- **"≈% of 5h" (builder's call):** the sum of rises in `five_hour.used_percentage` between consecutive status records **from that session**. When `resets_at` changes, the sum resets.
- **Remote default:** `ProjectStore` stores `remote: bool` per folder.
  - Toggling the satellite saves it.
  - New sessions in that folder launch with `--remote-control` when it is on, and start with remote shown on.
- **Model hint:** the dropdown says "Switching model re-reads the conversation without the cache discount."
- **Look:**
  - The design summary governs.
  - The satellite is a custom dish SVG and is green when on.
  - Send is green.
  - The top-bar "N remote" chip has an icon.
  - The title bar must not wrap at 1600 px.

## Review Focus

1. **A control change while Claude is working, or while the user has a half-typed draft,** must not inject text into the draft. It stays pending and is sent once the session is idle with an empty draft. Tests are in Task 2.
2. **No `rate_limits`** (an API-key login, or a fresh session before its first reply): the meters show the last saved value with its age, or "—", and never 0%. Tests are in Tasks 1 and 3.
3. **A window has already reset** (`resets_at` < now): show "reset", not the old percentage. Tests are in Tasks 1 and 3.
4. **A session ends with a pending change:** the pending change is dropped and nothing is written to a dead pty. Tests are in Task 2.
5. **Malformed status records** (null `context_window`, a string percentage, a missing `model`) must not stop status updates or crash the tile. Tests are in Task 1.

---

### Task 1: Usage from status records (backend)

**Files:**
- Create: `mainframe/usage.py`, `tests/test_usage.py`
- Modify: `mainframe/server/hub.py`, `mainframe/server/protocol.py`, `mainframe/__main__.py`, `tests/test_hub.py`

**Interfaces:**
- Produces:
  - `session_stats(data: dict, prev: SessionStats | None) -> SessionStats`, a frozen dataclass with `model_id`, `model_name`, `effort`, `tokens_in`, `tokens_out`, `context_pct`, `cost_usd`, `share_5h` (≈%) and `_last_5h: tuple[pct, resets_at] | None`. Fields not present are `None`.
  - `limits_from(data: dict, at: float) -> Limits | None`, with `five_hour` and `seven_day`, each `{pct, resets_at}` or `None`, plus `at`.
  - `LimitsStore(path).load() -> Limits | None` and `.save(Limits)`. The save is atomic (tmp + replace) and never raises.
- Hub messages:
  - `stats {sid, model_id, model_name, effort, tokens_in, tokens_out, context_pct, cost_usd, share_5h}` goes to the session's owner.
  - `limits {five_hour, seven_day, at}` is broadcast to every connection when it changes, and sent to each new connection right after auth (from the store when it isn't in memory).

- [x] **Step 1: Write the failing tests** in `tests/test_usage.py`:
  - `test_stats_from_real_record`: use the verified record shape. Expect model "Opus 5.5", effort "medium", and `context_pct` `None` when `used_percentage` is null.
  - `test_stats_bad_types_are_none`: string tokens, `context_window: null` and a missing model all become `None`, with no exception.
  - `test_share_5h_sums_rises`: from 10 to 12 to 15 gives 5. A drop is ignored.
  - `test_share_5h_resets_when_window_changes`: a new `resets_at` restarts the sum.
  - `test_limits_absent_returns_none`
  - `test_limits_partial`: only `five_hour` is present.
  - `test_limits_store_roundtrip_and_corrupt_file_returns_none`

  In `tests/test_hub.py`:
  - `test_status_record_sends_stats_to_owner`
  - `test_limits_broadcast_and_sent_on_connect`
  - `test_bad_status_record_does_not_stop_hooks`
- [x] **Step 2: Run them.** **Expected:** FAIL (no `mainframe.usage`).
- [x] **Step 3: Implement.** In `_poll_spool`, handle `kind == "status"` for known sids: update the stats and the limits, then send. Limits come from any session, because they're account-wide. `__main__` passes `LimitsStore(data_dir()/"limits.json")` to the Hub.
- [x] **Step 4: Run** `timeout 170 .venv/Scripts/python -m pytest -q`. **Expected:** all pass. Commit with the subject `v0.4.0: usage stats and limits from status records`.

### Task 2: Controls and the pending queue (backend)

**Files:**
- Create: `mainframe/controls.py`, `tests/test_controls.py`
- Modify: `mainframe/server/hub.py`, `mainframe/projects.py`, `mainframe/launcher.py`, `mainframe/desktop_api.py`, related tests

**Interfaces:**
- Produces:
  - `keys_for(kind: str, value: str | None) -> str`, where kind is `model|effort|remote|verbose|cancel`. An unknown kind or value raises `ValueError`.
  - `Draft.feed(data: str) -> None` and `.empty: bool`.
  - `ControlQueue`, which is per session:
    - `.request(kind, value)` keeps the latest value per kind.
    - `.ready(state, draft_empty) -> list[str]` returns keystrokes to send and clears them.
    - `.pending() -> dict[kind, value]`
- Hub:
  - Client `control {sid, kind, value}` → server `controls {sid, pending, remote, verbose}`.
  - `remote` and `verbose` are the hub's own tracked booleans. Remote starts from the project default; verbose starts `false`.
  - The queue is flushed after every status change and every input.
  - On session end the queue is discarded.
- Projects:
  - `ProjectStore.set_remote(folder, bool)`. `all()` includes `remote`.
  - The spawn reads it.
  - `claude_argv(..., remote: bool = False)` adds `--remote-control`.

- [x] **Step 1: Write the failing tests:**
  - `test_keys_for_each_control`, `test_keys_for_rejects_unknown`
  - `test_draft_printable_then_enter`, `test_draft_esc_and_ctrl_c_clear`, `test_draft_arrow_keys_do_not_dirty`
  - `test_queue_waits_while_working`, `test_queue_waits_for_empty_draft`, `test_queue_latest_value_wins`
  - `test_verbose_and_cancel_bypass_queue`
  - `test_hub_control_sends_when_idle`, `test_hub_control_pending_then_flushed_on_idle`, `test_hub_pending_dropped_on_end`
  - `test_remote_default_launches_with_flag`, `test_toggle_remote_saves_project_default`
- [x] **Step 2: Run them.** **Expected:** FAIL.
- [x] **Step 3: Implement.** The hub writes a remote toggle to `ProjectStore` itself. `DesktopApi.projects()` exposes `remote` to the UI.
- [x] **Step 4: Run the full pytest.** **Expected:** all pass. Commit with the subject `v0.4.0: controls with pending queue, remote default per project`.

### Task 3: Top bar limit meters (frontend)

**Files:**
- Create: `web/src/usage/UsageMeter.tsx`, `web/src/usage/format.ts`, `web/src/usage/format.test.ts`
- Modify: `web/src/net/hubClient.ts` (+ test), `web/src/App.tsx`, CSS

**Interfaces:**
- `hubClient`: `onLimits(cb) -> unsubscribe` (it replays the last value to new subscribers), `onStats(sid, cb)`, `onControls(sid, cb)` and `control(sid, kind, value)`.
- `format.ts`:
  - `meterView(window, at, now) -> {pct: number | null, label: string, warn: boolean, stale: boolean, reset: boolean, asOf: string}`
  - `resetsLabel(resets_at, now)`: "resets in 2h 14m" when under 24 h, otherwise "resets Fri 9 AM".
  - `formatTokens(n)`: 950 → "950", 58_200 → "58.2k", 1_250_000 → "1.25M".

- [x] **Step 1: Write the failing tests:**
  - `meterView`: 80 → no warn, 81 → warn; a past `resets_at` → reset; `at` 11 minutes old → stale; `null` window → "—".
  - `resetsLabel`: both forms.
  - `formatTokens`: the three values above.
  - `hubClient`: limits replay to a late subscriber; the `control` message shape.
- [x] **Step 2: Run them.** **Expected:** FAIL.
- [x] **Step 3: Implement** the two meters in the top bar: label, bar, %, "resets …", and an "as of" tooltip. Add the "N remote" chip, which counts sessions whose `controls.remote` is true. Labels collapse before the bar would wrap.
- [x] **Step 4: Run** `npx vitest run && npm run build`. **Expected:** pass. Commit with the subject `v0.4.0: 5-hour and weekly meters in the top bar`.

### Task 4: Controls row, input row and satellite (frontend)

**Files:**
- Create: `web/src/tiles/Controls.tsx`, `web/src/tiles/InputRow.tsx`, `web/src/tiles/controlsModel.ts` (+ test), `web/src/ui/Dropdown.tsx`
- Modify: `web/src/tiles/Tile.tsx`, `web/src/tiles/Tile.css`

**Interfaces:**
- Consumes the hubClient additions from Task 3, and `composeSend` / `SUBMIT_DELAY_MS` from `tiles/compose`, the same as the M box uses.
- `controlsModel.ts`:
  - `MODELS = [{value:"opus",label:"Opus"},{value:"sonnet",label:"Sonnet"},{value:"haiku",label:"Haiku"}]`
  - `EFFORTS = ["low","medium","high","xhigh","max"]`
  - `currentModel(stats) -> value | null` matches `model_id` containing the alias.
  - `statsLine(stats) -> string` uses the Global Constraints format and "—" for missing parts.

- [x] **Step 1: Write the failing tests:**
  - `currentModel`: "claude-opus-5-5" → "opus"; unknown → null.
  - `statsLine`: full record → `58.2k in · 9.4k out · context 34% · ≈3% of 5h`; empty stats → `— in · — out · context —`.
  - Dropdown keyboard: arrows, Enter, Esc; Esc must not reach the terminal.
- [x] **Step 2: Run them.** **Expected:** FAIL.
- [x] **Step 3: Implement.**
  - **Where it shows.** L tiles, pop-out and full screen get the controls row (Model / Thinking / Verbose dropdowns on the left, stats on the right, cost in the tooltip) above an input row (text field, Cancel, green Send). The full-screen top bar shows the same controls.
  - **Pending.** A pending value shows on its dropdown as "→ Sonnet (pending)".
  - **Input.** Enter sends; Shift+Enter adds a new line.
  - **Satellite.** The header satellite button toggles remote and shows its state (green when on).
  - **Focus.** Keyboard focus returns to the terminal after a dropdown choice.
- [x] **Step 4: Run** `npx vitest run && npm run build`. **Expected:** pass. Commit with the subject `v0.4.0: controls row, input row, satellite toggle`.

### Task 5: Acceptance and merge

- [x] **Step 1: Hands-on with the user (v0.4.0):**
  1. The top-bar meters match OldApp's numbers and reset times.
  2. Changing Model and Thinking while idle takes effect: the status line or `/status` agrees. Doing it while Claude is working shows pending, then applies when idle.
  3. Verbose toggles the detailed view.
  4. Send and Cancel work.
  5. The satellite turns remote on and off. A new session in that folder starts remote-on.
  6. The stats line updates after each reply.
- [x] **Step 2:** Record "Plan 4 acceptance" in `docs/spike-results.md` and move deferred minors to `docs/followups.md`. Commit.
- [x] **Step 3:** Merge per the D:\Git rules, rerun the tests, then delete the branch and the plan workspace.
