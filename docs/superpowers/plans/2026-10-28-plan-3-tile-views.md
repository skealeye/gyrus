# Plan 3 — Tile menu, sizes and views Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tiles become fully controllable:
- a right-click menu (Rename, project color, Open folder, Close), with names and colors saved across launches
- S/M/L sizes, where M is a clean question-and-answer view built from the transcript
- drag to reorder
- a pop-out view and a full-screen view

**Architecture:**
- **Project settings** live in a small JSON store reached through `DesktopApi`.
- **The M view** comes from the session transcript. The Hub learns each session's `transcript_path` from hook data, parses the transcript on request, and tells the UI when it changes.
- **The xterm stays mounted for the tile's whole life.** S, M, pop-out and full screen are CSS states of the same tile, so the terminal is never re-created or re-parented.

**Tech Stack:** as in Plans 1–2.

**Spec:** `docs/superpowers/specs/2026-10-27-mainframe-design.md`, sections 5 (tile view, sizes, right-click, pop-out, full screen) and 5b. Look: `docs/design/claude-design/preview/Main.html` for the M conversation style and the tile chrome; `docs/design/mainframe-mockup.html` for the right-click menu, pop-out and full screen.

## Global Constraints

**Carried over from Plans 1–2:**
- Windows 11, Python ≥3.14.
- Never call `Path.resolve()` on D: paths.
- Never use alert/confirm/prompt.
- Theme tokens come from `web/src/theme.css`.
- Motion keys off `html[data-motion="reduced"]`.
- Bounce easing is `cubic-bezier(.34,1.45,.64,1)`; fades use `(.2,.7,.2,1)`.

**Version and git:**
- Version **0.3.0** everywhere (same file list as before). Bump it in Task 1.
- Commit subjects start with `v0.3.0:`.
- Branch `plan-3-tile-views`. Tick checkboxes in the same commit as the task.

**Colors:**
- **Swatches:** `["#4dabf7","#69db7c","#ffa94d","#da77f2","#ff8787","#3bc9db","#ffd43b","#9aa1ad"]`. The first six are the auto-assigned palette.
- **Project color** applies to every tile of that folder and is saved per folder.

**Names:**
- **Rename** changes this tile's name and saves it as the folder's base name. New tiles in that folder use it, deduped with " · 2", " · 3".
- An empty or whitespace-only rename cancels.
- Names are capped at 40 characters, and long names get an ellipsis in the header.

**Sizes (grid tracks):**
- **S** spans 1 column and 1 short row (header plus one line).
- **M** spans 1 column and 2 rows.
- **L** spans 2 columns and 2 rows.
- New tiles default to **L**. Sizes are per tile for this run only; saving them comes with restore-on-launch in Plan 6.

**Esc always goes to the terminal** (it interrupts Claude) **(builder's call, overrides spec 5's "Esc closes")**:
- Pop-out closes on a backdrop click, its ✕, or **Shift+Esc**.
- Full screen exits through its bar button or **Shift+Esc**.

**Never send a zero-size resize to the pty.** While a tile's terminal is hidden (S or M), fitting is skipped. It re-fits when shown again.

## Review Focus

1. **The terminal is hidden (S or M) and then shown again** (L, pop-out or full screen). No 0×0 or tiny resize reaches Claude, and it shows at the right size. Test: Task 4 `shouldFit false for zero-size container` (vitest) plus a manual check.
2. **Long transcripts** (thousands of lines, with large tool outputs). The conversation request returns in under 300 ms and is capped to the last 50 exchanges. Test: Task 3 `test_conversation_caps_and_is_fast`.
3. **The transcript is missing or unreadable, or contains lines Mainframe doesn't recognize.** M shows "Conversation will appear after the first reply". Bad lines are skipped and nothing crashes. Test: Task 3 `test_conversation_skips_unknown_and_bad_lines`, `test_conversation_missing_file`.
4. **Rename edge cases:** empty, whitespace-only, an 80-character name, or a name that duplicates another tile's. Test: Task 2 `cleanName rejects blank and trims to 40`, `tileName honours custom base`.
5. **Corrupt project settings file.** Defaults are used and the corrupt file isn't overwritten until the next successful change. Test: Task 1 `test_project_store_tolerates_corrupt_file`.

---

### Task 1: Version bump, project settings store and desktop actions

**Files:**
- Create: `mainframe/projects.py`, `tests/test_projects.py`
- Modify: `mainframe/desktop_api.py`, `tests/test_desktop_api.py`, the version files

**Interfaces:**
- Produces:
  - `class ProjectStore(path: Path)`:
    - `all() -> dict[str, dict]`, keyed by `os.path.normcase(folder)`, with values `{"folder": str, "name"?: str, "color"?: str}`
    - `set_name(folder, name: str | None)`
    - `set_color(folder, color: str | None)`
    - Writes are atomic (`.tmp` + `os.replace`). The file is `data_dir()/"projects.json"`.
  - **New `DesktopApi` methods:**
    - `projects() -> dict`
    - `set_project_name(folder, name) -> dict`
    - `set_project_color(folder, color) -> dict` (both setters return the updated `projects()`)
    - `open_folder(folder) -> bool` (`os.startfile`; returns False on error)
  - **Validation:** only colors in the swatch list are accepted; an unknown color is rejected with no change.
- [x] **Step 1:** Bump the version to 0.3.0.
- [x] **Step 2: Write failing pytest tests:**
  - `test_project_store_roundtrip`
  - `test_project_store_case_insensitive_keys`
  - `test_project_store_tolerates_corrupt_file`
  - `test_set_project_color_rejects_unknown`
  - `test_open_folder_missing_returns_false` (inject `startfile`)
- [x] **Step 3: Run them.** **Expected:** FAIL.
- [x] **Step 4: Implement.**
- [x] **Step 5: Run** the full `pytest`. **Expected:** all pass. Commit `v0.3.0: project settings store and desktop actions`.

### Task 2: Right-click tile menu

**Files:**
- Create: `web/src/tiles/TileMenu.tsx` + `TileMenu.css`, `web/src/tiles/names.ts` + `names.test.ts`
- Modify: `Tile.tsx`, `App.tsx`, `tileModel.ts`

**Interfaces:**
- Consumes: the Task 1 `DesktopApi` methods (`window.pywebview.api.*`).
- Produces:
  - `cleanName(raw: string): string | null`. Trims and caps at 40 characters. Returns null for blank.
  - `tileName(folder, existing, customBase?: string)`, an extension of the existing function.
  - `tileColor(folder, projects)`. Returns the saved color, else `projectColor(folder)`.
- **Menu:**
  - It opens on right-click of the tile header, positioned at the pointer and kept inside the window.
  - Items:
    - **Rename…**: turns the header name into an inline input. Enter saves, Esc or blur cancels.
    - **Project color**: the 8 swatches, with the current one ringed.
    - **Open folder**
    - **Close session**: the same path as ✕, including the busy confirm.
  - It closes on outside click, Esc or after an action.
  - Keyboard: ↑/↓, Enter, Esc.
- [x] **Step 1: Write failing vitest tests:**
  - `cleanName rejects blank and trims to 40`
  - `tileName honours custom base`
  - `tileColor prefers saved color`
- [x] **Step 2: Run them.** **Expected:** FAIL.
- [x] **Step 3: Implement the helpers, then the menu and its wiring.**
  - App loads `projects()` once at start.
  - A recolor updates every tile of that folder live.
  - A rename updates this tile and saves the base name for that folder.
- [x] **Step 4: Run** `npx vitest run && npm run build`. **Expected:** pass. Commit `v0.3.0: right-click tile menu with saved names and colors`.

### Task 3: Conversation from the transcript

**Files:**
- Create: `mainframe/transcript.py`, `tests/test_transcript.py`, `tests/fixtures/transcript_basic.jsonl`
- Modify: `mainframe/server/hub.py`, `mainframe/server/protocol.py`, `tests/server/test_hub.py`

**Interfaces:**
- Produces:
  - `@dataclass Exchange(question: str, answer: str, tools: int, at: float)`
  - `conversation(path: Path, limit: int = 50) -> list[Exchange]`. It reads the transcript JSONL with these rules:
    - **Question:** a `type=="user"` record whose `message.content` is a string, or contains `text` parts (not `tool_result`).
    - **Answer text:** the `text` parts of `type=="assistant"` records after that question, concatenated.
    - **Tools:** the count of `tool_use` parts after that question.
    - **Skipped:** sidechain/subagent records (`isSidechain: true`), meta or command records, and unknown or bad lines.
    - It returns the last `limit` exchanges.
  - **Hub behavior:**
    - It records `transcript_path` per sid from any hook event's data.
    - Client → server `{"t":"conversation","sid"}` replies `{"t":"conversation","sid","exchanges":[{question,answer,tools,at}]}`. The parse runs via `asyncio.to_thread`. A missing path or file returns `[]`.
    - After a `UserPromptSubmit` or `Stop` hook for a sid, it sends `{"t":"conversation_changed","sid"}`.
- **Fixtures:** build them from the *structure* of real transcripts in `~/.claude/projects/` (read-only; copy no real content), including tool_use/tool_result pairs, a sidechain record, a meta record and one malformed line.
- [x] **Step 1: Write failing tests:**
  - `test_conversation_basic_pairs`
  - `test_conversation_counts_tools`
  - `test_conversation_skips_unknown_and_bad_lines`
  - `test_conversation_missing_file`
  - `test_conversation_caps_and_is_fast`: a generated transcript of 5 000 lines with 200 KB tool outputs. The result has 50 exchanges in under 300 ms.
  - Hub: `test_conversation_request_returns_exchanges`, `test_conversation_changed_after_stop`
- [x] **Step 2: Run them.** **Expected:** FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** the full `pytest`. **Expected:** all pass. Commit `v0.3.0: conversation view data from transcripts`.

### Task 4: S/M/L sizes

**Files:**
- Create:
  - `web/src/tiles/Conversation.tsx` + `Conversation.css`
  - `web/src/tiles/sizes.ts` + `sizes.test.ts`
  - `web/src/tiles/StatusLine.tsx`
- Modify: `Tile.tsx`, `Tile.css`, `TerminalPane.tsx`, `index.css` (grid), `hubClient.ts` (+ test)

**Interfaces:**
- Consumes: the Task 3 protocol.
- Produces:
  - In `hubClient.ts`:
    - `conversation(sid): Promise<Exchange[]>`
    - `onConversationChanged(sid, cb)`, which returns an unsubscribe
  - In `sizes.ts`:
    - `type TileSize = "S"|"M"|"L"`
    - `gridSpan(size): {cols: number, rows: number}`: S→1×1, M→1×2, L→2×2, with a short row track for S.
    - `shouldFit(width, height): boolean`, which is false when either is under 50 px.
  - `TerminalPane` skips fitting and resize while `shouldFit` is false.
- **Header:** the S/M/L segmented control on dark chips (as in the design).
- **S body:**
  - **In `permission`:** the permission message plus inline **Yes** (sends `"1"`) and **No** (sends Esc `"\x1b"`).
  - **Otherwise:** "Claude: …" when in your_turn, else "Last: …", from `status.message`, on one line with an ellipsis.
- **M body:**
  - The `Conversation` component: each question as a bubble, a dim "· N tool calls hidden" line, then the answer in readable prose. Paragraphs and `code` spans are enough; full markdown isn't needed.
  - It auto-scrolls to the newest exchange and re-fetches on `conversation_changed`.
  - Empty state: "Conversation will appear after the first reply".
  - **In `permission`:** a 3-option card is pinned above the input: **Yes** (`"1"`), **Yes, don't ask again** (`"2"`), and **No, tell Claude** (`"3"`). It shows the permission text from `status.message`. Keys 1/2/3 work while the card has focus.
  - The input row is below it. Typing there and pressing Enter sends the text plus `"\r"` to the pty.
- **L body:** the terminal, plus the controls row and the input as today.
- **The terminal stays mounted** in every size; it's hidden with CSS in S and M.
- [x] **Step 1: Write failing vitest tests:**
  - `gridSpan per size`
  - `shouldFit false for zero-size container`
  - `conversation request resolves exchanges`
  - `conversation_changed routed to subscriber`
- [x] **Step 2: Run them.** **Expected:** FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** `npx vitest run && npm run build`. **Expected:** pass. Commit `v0.3.0: S/M/L tile sizes with conversation view`.

### Task 5: Pop-out and full screen

**Files:**
- Create: `web/src/tiles/views.ts` + `views.test.ts`
- Modify: `Tile.tsx`, `Tile.css`, `App.tsx`

**Interfaces:**
- Produces in `views.ts`:
  - `type TileView = "grid"|"popout"|"fullscreen"`
  - `nextView(current: TileView, action: "popout"|"fullscreen"|"close"): TileView`
  - At most one tile is out of the grid at a time; opening another returns the first to the grid.
- **Header buttons:** ⧉ pop-out and ⛶ full screen, on dark chips.
- **Pop-out:**
  - The same tile element becomes `position: fixed`, centered, about 82vw × 78vh, showing the full terminal at any size.
  - A sibling backdrop blurs (~7 px) and dims the grid.
  - It closes on a backdrop click, the ✕ in its header, or Shift+Esc.
  - It opens with a scale-and-fade animation (motion setting applies).
- **Full screen:**
  - The tile fills the window as a plain terminal with no frame.
  - A slim top bar shows the color dot, name, status pill, the controls (when Plan 4 lands; a placeholder is fine now) and **Exit full screen (Shift+Esc)**.
  - The top bar of Mainframe and the other tiles are hidden.
- **Refit:** the terminal refits when entering or leaving either view, through the existing settle and resize path.
- [x] **Step 1: Write failing vitest tests:**
  - `nextView opens and closes`
  - `opening a second view returns the first to grid`
- [x] **Step 2: Run them.** **Expected:** FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** `npx vitest run && npm run build`. **Expected:** pass. Commit `v0.3.0: pop-out and full-screen views`.

### Task 6: Drag to reorder

**Files:**
- Create: `web/src/tiles/reorder.ts` + `reorder.test.ts`
- Modify: `Tile.tsx`, `App.tsx`, `Tile.css`

**Interfaces:**
- Produces: `moveTile(order: string[], from: string, to: string, place: "before"|"after"): string[]`
- **Behavior:**
  - The drag starts only from the header grip (⋮⋮), using HTML5 drag or pointer events.
  - While dragging, a drop indicator shows before or after the hovered tile.
  - Dropping reorders the tiles. Ctrl+J order follows on-screen order.
  - Free corner-resize is **out of scope**, since S/M/L covers sizing; it's logged in `docs/followups.md`.
- [x] **Step 1: Write failing vitest tests:**
  - `moveTile before`
  - `moveTile after`
  - `moveTile onto itself is no-op`
- [x] **Step 2: Run them.** **Expected:** FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** `npx vitest run && npm run build`. **Expected:** pass. Commit `v0.3.0: drag to reorder tiles`.

### Task 7: Acceptance and merge

- [x] **Step 1: Hands-on with the user:**
  1. Right-click: Rename, recolor (all tiles of that folder change), Open folder, and the name and color survive a relaunch.
  2. Switch S/M/L. M shows the conversation and updates after a reply. S shows the one-liner, and permission Yes/No works.
  3. Going back to L shows the terminal at the right size, with no garbled redraw.
  4. Pop-out: the background blurs, a backdrop click closes it, and Esc still interrupts Claude inside it. Full screen works the same way, and Shift+Esc exits both.
  5. Drag a tile by its grip to a new position.
- [x] **Step 2:** Record the results in `docs/spike-results.md` under "Plan 3 acceptance". Commit.
- [x] **Step 3:** Merge per the D:\Git rules: `git branch -f master plan-3-tile-views`, `git switch master`, the full tests, then delete the branch.
