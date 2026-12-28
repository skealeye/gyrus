# Plan 6: Catch up (navigation) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build one overlay, Catch up. It shows every session's status, your last question and Claude's last answer, flags what changed since you looked, filters by anything said, expands a session's history in place, and opens or pops out a session.

**Architecture:**
- **The hub keeps a per-session summary up to date** and sends it to the frontend: last question, last answer text, last activity time and exchange count. It updates the summary whenever the transcript or the status changes. History (up to 200 exchanges) is fetched on demand.
- **Pure TS modules** hold the rules: ordering, filter matching, NEW tracking, the amber "asking" rule, and keyboard movement.
- **A React overlay** renders cards or list rows. It uses Plan 5's promote and pop-out paths to open a session.
- **A small terminal API** scrolls a session's xterm to a question.

**Tech Stack:** as Plans 1–5: Python 3.14, websockets, pytest; React 19, vitest (pure-function tests only), xterm.js plus `@xterm/addon-search` (new).

**Spec:** `docs/superpowers/specs/2026-10-29-catch-up-design.md` is the authority, including §8a. Look and motion come from the mockup `docs/design/prototypes/catch-up.html`. Copy its CSS values, the FLIP slide (340 ms, `cubic-bezier(.3,.85,.3,1)`) and the in-row expand rule.

## Global Constraints

- **Version:** bump to **0.6.0** in `mainframe/__init__.py`, `web/package.json` and the top two `version` entries of `web/package-lock.json`, `web/src/version.ts` and `tests/test_app.py`. This happens in Task 4, the last code task. Commit subjects start with `v0.6.0: `.
- **Shortcuts:**
  - **Ctrl+Shift+K** toggles Catch up.
  - **Ctrl+Shift+H** opens it with the focused session's history expanded.
  - Plain Ctrl+K and Ctrl+H must reach the terminal.
  - While Catch up is open, keys go to it, and Esc closes it without reaching Claude.
- **UI wording:** never "field" or "sideline". Use "open · slot N" or "minimized".
- **Ordering:** needs-you, then working, then idle. Within each group, the newest last activity comes first.
- **Needs you** comes from the existing status (`permission`, `your_turn`).
- **NEW:** `lastActivity > lookedAt[sid]`.
  - `lookedAt` is set while a tile has keyboard focus, and when the session is opened from Catch up.
  - Neither visibility nor selection in Catch up counts.
  - It is kept in memory only (not saved).
- **Last activity** is the later of the transcript's last change and the session's last status change.
- **The last answer** is the last non-empty text block of the latest exchange, shown up to 3 lines. It shows amber with "?" when the status is `permission`, or when its last paragraph ends with "?".
- **No transcript yet:** "No questions yet".
- **History and filter scope:** the latest **200** exchanges per session. The Conversation view keeps its 50.
- **Catch up never sends input to a session.** Opening a session uses Plan 5's promote. Pop out promotes first, then pops out, then closes the overlay.
- **Reduced motion:** no rise, slide or unfold.
- **List or Cards choice:** saved in `localStorage` (`mf-catchup-view`).

## Review Focus

1. **Shortcut pass-through:** Ctrl+K and Ctrl+H typed in a terminal still reach Claude, and Ctrl+Shift+K works while a terminal has focus. Tested in Task 3 on the shortcut matcher.
2. **Twenty sessions with long transcripts:** opening Catch up renders straight away from the cached summaries. No transcript is read when the overlay opens. Tested in Task 1: the hub serves `summaries` from its cache without touching files.
3. **Transcript edge cases:** a turn that ends in tool calls, with no closing text; a last question that is a slash command (skipped); `/clear` or `/resume` switching transcripts mid-session. The summary must follow the new transcript. Tested in Task 1.
4. **A filter that matches only an older exchange:** the card shows that exchange, marked as an earlier match, and a match in the session name wins over one in the history. Tested in Task 2.
5. **NEW never sticks or flickers:** focusing a tile clears its NEW, and a status flip on an unfocused tile sets it. The auto-selected first card in Catch up does not clear it. Tested in Task 2.

---

### Task 1: Session summaries and history (Python)

**Files:**
- Modify: `mainframe/transcript.py`, `mainframe/server/hub.py`, `mainframe/server/protocol.py`
- Test: `tests/test_transcript.py`, `tests/test_hub.py`

**Interfaces (produces):**
- `Exchange` gains `last: str`, the last non-empty assistant text block of that exchange.
- `conversation(path, limit=50)` keeps its signature. `history(path) = conversation(path, 200)`.
- `summary(path) -> {question, answer, at, count} | None`. It reads only the file's tail. `count` is the number of exchanges seen, capped at 200.
- **Hub messages:**
  - Client sends `summaries{}` and gets back `summaries{items:[{sid, question, answer, at, count, activity}]}`, served from the cache.
  - The hub pushes `summary{sid, question, answer, at, count, activity}` on every transcript or status change.
  - Client sends `history{sid}` and gets back `history{sid, exchanges:[{question, answer, last, tools, at}]}`.

- [x] **Step 1:** Write tests:
  - `last` is the final text block, not the whole joined turn.
  - A turn ending in tool calls still gives the previous text block.
  - Slash commands are skipped.
  - `summary` on a missing file returns None.
  - Through the hub with a fake spool and transcript:
    - a status change updates `activity` and pushes `summary`
    - `conversation_changed` refreshes the cached summary
    - SessionStart after `/clear` switches the transcript and the summary follows it
    - `summaries` doesn't read files (Review Focus 2: patch `summary` to count calls)
    - `history` returns at most 200 exchanges
- [x] **Step 2:** Run `.venv/Scripts/python -m pytest tests/test_transcript.py tests/test_hub.py -q`. Expected: FAIL.
- [x] **Step 3:** Implement. Refresh summaries in a thread (`asyncio.to_thread`), debounced per session (250 ms), on `conversation_changed` and on transcript switches.
- [x] **Step 4:** Run the full `pytest -q`. Expected: all pass (the known NAS-flaky tests may need one rerun).
- [x] **Step 5:** Commit `v0.6.0: session summaries and history`, with the Task 1 boxes ticked.

### Task 2: Catch up model (pure TS)

**Files:**
- Create: `web/src/catchup/model.ts` (+ `model.test.ts`)
- Modify: `web/src/net/hubClient.ts` (types and the `summaries`/`summary`/`history` methods; their tests in `hubClient.test.ts`)

**Interfaces (produces):**
- `type Summary = {sid, question, answer, at, count, activity}`
- `order(items, statusOf): Summary[]`
- `asking(summary, status): boolean`
- `matchCard(filter, name, summary, history?): {hit: boolean, shown?: {question, answer}, earlier: boolean, ranges}`
- `isNew(summary, lookedAt): boolean`
- `moveSel(sel, key, count, cols): number`
- `hubClient.summaries(): Promise<Summary[]>`, `onSummary(cb)` and `history(sid): Promise<Exchange[]>`

- [x] **Step 1:** Write tests:
  - Ordering by group, then by activity.
  - `asking` for permission, for a "?" ending, and for neither.
  - `matchCard`:
    - a name match
    - a match in the latest exchange
    - a match only in an older exchange (`earlier: true`, that exchange shown)
    - a name match beats a history match (Review Focus 4)
    - case-insensitive, with highlight ranges
  - `isNew` cases: a status flip sets it, and looking clears it (Review Focus 5).
  - `moveSel` in the grid (cols 3, edges clamp) and in the list (cols 1).
  - hubClient: the request/response round-trip, and `onSummary` dispatch.
- [x] **Step 2:** Run `cd web && npx vitest run src/catchup src/net`. Expected: FAIL.
- [x] **Step 3:** Implement.
- [x] **Step 4:** Run `npx vitest run && npx tsc -b`. Expected: all pass.
- [x] **Step 5:** Commit `v0.6.0: catch up model`, with the boxes ticked.

### Task 3: Catch up overlay

**Files:**
- Create: `web/src/catchup/CatchUp.tsx`, `web/src/catchup/catchup.css`
- Modify: `web/src/App.tsx` (title-bar button, shortcuts, `lookedAt` tracking on tile focus, open and pop-out wiring), `web/src/field/shortcuts.ts` (+ test)

**Interfaces:** consumes Task 2's model and the hubClient methods, and Plan 5's `promoteKey` and pop-out view action, and the existing statuses.

- [x] **Step 1:** Write tests:
  - `matchShortcut` maps Ctrl+Shift+K to `"catchUp"` and Ctrl+Shift+H to `"catchUpHistory"`.
  - Ctrl+K and Ctrl+H return null (Review Focus 1).
- [x] **Step 2:** Run the tests and watch them fail.
- [x] **Step 3:** Implement the overlay from the mockup.
  - **Layout:** a blurred backdrop, the header with counts, the Cards/List switch, the filter (focused on open), and the cards.
  - **Card content:** name, NEW, status pill, time, You line, last answer (amber when asking), where, Open / History (n) ▾ / Pop out.
  - **List rows:** keep only the History toggle.
  - **Expanding:** one card at a time, kept in its row (`grid-row` set from its index and the column count) with the FLIP slide. History is loaded with `history(sid)` and shows a spinner while it loads.
  - **Filter:** uses `matchCard`. History for every session is fetched lazily the first time a filter is typed, then cached until that session's `summary` changes.
  - **Keys:** arrows, Enter, Space and Esc. Ctrl+Shift+K toggles the overlay. Ctrl+Shift+H opens it with the focused session's card expanded.
  - **Opening a session** marks it looked at. **Pop out** promotes, pops out and closes the overlay.
  - **lookedAt** is updated while a tile has focus: on focus, and on each `summary` for the focused session.
  - **The choice of view** is saved in `localStorage`.
  - **Reduced motion** turns off the animations.
- [x] **Step 4:** Run vitest, `tsc -b`, `npm run build` and pytest. Expected: all pass.
- [x] **Step 5:** Run headless Chromium checks against a stub hub that answers `summaries`/`history`:
  - 20 sessions, opened with Ctrl+Shift+K.
  - Order, NEW and amber are right.
  - Filtering finds an older exchange.
  - An expanded card stays in its row, and the others slide.
  - Enter opens a minimized session onto the layout with focus.
  - Pop out works.
  - Esc doesn't reach the terminal.
  - No console errors.
- [x] **Step 6:** Commit `v0.6.0: catch up overlay`, with the boxes ticked.

### Task 4: Jump to a question in the terminal

**Files:**
- Modify: `web/package.json` (add `@xterm/addon-search`), `web/src/TerminalPane.tsx`, `web/src/catchup/CatchUp.tsx`, `web/src/App.tsx`; version files
- Test: a pure helper `searchTextFor(question): string` (first line, trimmed, at most 120 characters) in `web/src/catchup/model.test.ts`

**Interfaces:** `TerminalPane` registers `findInScrollback(text): boolean` per session, through a ref map that App owns. It scrolls to the last match and highlights it briefly.

- [x] **Step 1:** Write tests for `searchTextFor`: multi-line, long, and leading/trailing whitespace.
- [x] **Step 2:** Run the tests and watch them fail.
- [x] **Step 3:** Implement.
  - Clicking a history question opens the session the same way as Open, then calls `findInScrollback(searchTextFor(q))`.
  - On a miss, the toast reads "That part is no longer in the terminal; showing the latest".
  - Bump the version to 0.6.0.
- [x] **Step 4:** Run vitest, `tsc -b`, the build and pytest. Expected: all pass.
- [x] **Step 5:** Headless check:
  - A stub session prints 200 lines including a known question.
  - Clicking that question in History scrolls the terminal so the line is visible.
  - A question that is not in the scrollback shows the toast.
- [x] **Step 6:** Commit `v0.6.0: jump to a question`, with the boxes ticked.

### Task 5: Acceptance and merge

- [x] **Step 1: Hands-on with the user (v0.6.0):**
  1. Ctrl+Shift+K with your real sessions: what needs you is on top, and the last question and answer are right.
  2. NEW appears for sessions that changed while you were away, and clears when you focus them.
  3. The filter finds something you asked earlier in a session.
  4. History expands in its row, and clicking a question scrolls the terminal there.
  5. Open and Pop out from Catch up, including for a minimized session.
  6. List view, including History in List view.
- [x] **Step 2:** Record "Plan 6 acceptance" in `docs/spike-results.md`, and move the deferred minor issues to `docs/followups.md`. Commit.
- [x] **Step 3:** Merge per the D:\Git rules, rerun the tests, then delete the branch and the plan workspace.
