# Plan 5: Field, Sideline and Layouts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the tile grid and S/M/L sizes with a field of layout slots and a collapsible sideline of session chips. Add built-in and custom layouts (gallery and editor), drag and drop with the card-shuffle swap, and placement that is saved between launches.

**Architecture:**
- **Pure TS modules** hold all the rules and get most of the tests:
  - `web/src/layout/` holds the layout data and math: built-ins, zones, the Auto computation and the editor operations.
  - Placement state covers slots, pins, focus recency, bumped sessions, promote/place/evict, and new-session landing.
- **`App` keeps every session's `Tile` mounted for the session's whole life, in a stable order.**
  - A field tile is placed with `grid-area` on the field grid.
  - A sideline session's tile stays mounted but hidden.
  - The sideline renders chips separately.
  - Moves change only style, so xterm.js never remounts.
- **Python** adds a `LayoutStore` (JSON in `%APPDATA%\Mainframe`) behind two `desktop_api` calls.

**Tech Stack:** the same as Plans 1–4: Python 3.14, pytest; React 19, vitest (pure-function tests; there is no DOM test environment), the View Transitions API (WebView2).

**Spec:** `docs/superpowers/specs/2026-10-28-field-sideline-layouts-design.md` (authority for behavior, including §8a calls). Look and motion come from the prototype `docs/design/prototypes/stage-dock.html`. Copy its CSS values and keyframes; don't copy its DOM approach, since it rebuilds the DOM on every render.

## Global Constraints

- **Version:** bump to **0.5.0** in `mainframe/__init__.py`, `web/package.json` and the top two `version` entries of `web/package-lock.json`, `web/src/version.ts` and `tests/test_app.py`. Commit subjects start with `v0.5.0: `.
- **A terminal is never recreated by any move:** promote, swap, sideline, layout switch, sideline collapse, or a view change. Each session's `TerminalPane` mounts once.
- **Pty resizes only after the settle** (the existing 120 ms `settle` and unchanged-size skip in `TerminalPane`). Animations and the sideline slide must not cause more than one resize per terminal per move.
- **Shortcuts:**
  - **Ctrl+Shift+B** toggles the sideline.
  - **Ctrl+Shift+L** opens the gallery.
  - **Ctrl+Alt+1–9** pick the Nth layout in gallery order.
  - **Ctrl+J** promotes the next waiting session.
  - **Ctrl+B, Ctrl+L and Ctrl+1–9 without modifiers must reach the terminal.**
- **Layout data:**
  - Shape: `{ id, name, cols: number[], rows: number[], zones: {c, r, cs, rs}[] }`.
  - Limits: 1–6 columns and 1–6 rows, each fr between 0.2 and 20, and at least one zone.
  - Zones stay in bounds and don't overlap.
  - Zones are ordered row then column; that order is the fill order.
  - Names are trimmed and at most 40 characters.
  - Custom ids start with `c-`.
- **Built-ins, in gallery order:**

  | Layout | Shape |
  |---|---|
  | Auto | dynamic |
  | Side by side | dynamic, one row, ≈340 px per slot, max 4 |
  | Stacked | dynamic, one column, ≈200 px per slot, max 4 |
  | Quad | 2×2 |
  | Main + 2 | cols 3:2, rows 1:1; zones (0,0,1,2), (1,0), (1,1) |
  | Quad + bar + side | cols 1:1:1, rows 2:2:1.3; zones (0,0), (1,0), (2,0,1,3), (0,1), (1,1), (0,2,2,1) |
  | Priority grid | cols 1:2:1, one row |

  - **Auto:** columns = clamp(⌊field width / 460⌋, 1, 3) and rows = clamp(⌊field height / 330⌋, 1, 2). A tall field (height > 1.3 × width) gets 1 column.
- **Sideline:**
  - It's a 170 px column on the left. When the window is under 640 px wide, it's a 34 px row across the top.
  - Chips sort waiting first, then by open order.
  - It collapses with a 280 ms slide. Closed, the toggle shows an amber count of waiting sideline sessions.
  - Open is the default.
- **Motion:**
  - Moves take 380 ms on `cubic-bezier(.34,1.25,.5,1)`.
  - Swap: the mover gets `vt-lift` (scale 1.07, rotate −1.6°, deeper shadow) and the other gets `vt-dip` (scale 0.88, brightness 0.6), both peaking at 45%.
  - Both get a 520 ms landing glow in the project color.
  - With `html[data-motion="reduced"]`, everything is instant.
  - If the morph of a live terminal flickers or blanks in WebView2, that move crossfades instead (spec §8a).
- **Saved state:** `%APPDATA%\Mainframe\layouts.json`.
  - Contents: `{custom: Layout[], active: id, sidelineOpen: bool, swapOut: "auto"|"manual", slots: {normcase(folder): index}, pinned: [normcase(folder)]}`.
  - A missing, corrupt or invalid file, or an invalid entry, falls back to defaults or is dropped. It never crashes.

## Review Focus

1. **Scrollback survives every move.** Type in a session, swap it, sideline it, switch layouts, collapse the sideline, then bring it back: the screen and scrollback are intact. The test is in Task 3: a placement change produces the same tile key order in App's render list.
2. **Auto shrink and grow:** narrowing the window drops Auto from 4 slots to 2, and widening restores it. The two bumped sessions return to the field first, in their old slots if they're free. The test is in Task 1.
3. **Claude's keys pass through:** Ctrl+B, Ctrl+L, Ctrl+1 and Ctrl+Shift+anything not listed reach the terminal. The test is in Task 3, on the shortcut matcher.
4. **A bad `layouts.json`** (truncated JSON, zones out of bounds, overlapping zones, 0 columns, a 500-character name) loads with defaults or drops the bad layout. The test is in Task 2.
5. **Twenty sessions:** with 20 sessions, the sideline scrolls, waiting chips sort to the top, and Ctrl+J reaches a waiting session even while the sideline is collapsed. The tests are in Task 1 (`nextWaiting` over hidden sessions) and in acceptance.

---

### Task 1: Layout and placement model (pure TS)

**Files:**
- Create: `web/src/layout/layouts.ts`, `web/src/layout/placement.ts`
- Test: `web/src/layout/layouts.test.ts`, `web/src/layout/placement.test.ts`

**Interfaces (produces):**
- `type Zone = {c,r,cs,rs}`, `type Layout = {id,name,cols,rows,zones}`, `type DynamicLayout = {id,name,dynamic:"auto"|"cols"|"rows"}`, `BUILTINS`
- `grid(layout, fieldW, fieldH): {cols:number[], rows:number[], zones:Zone[]}`: fixed layouts pass through; dynamic ones are computed from the field size.
- `validLayout(x: unknown): Layout | null`: enforces the Global Constraints limits and sorts zones.
- Editor operations: `addZone(l, z)` (removes overlapping zones), `removeZone`, `setTrackCount(l, "cols"|"rows", n)` (clips zones), `resizeTrack(l, key, i, deltaFr)` (min 0.2, keeps the sum), `fillCells`, `evenSizes`.
- `type Placement = {slots:(key|null)[], pinned:Set<key>, lastFocus:Record<key,number>, bumped:key[]}`.
- Functions: `promote(p, key, slotCount, swapOut)`, `place(p, key, slot)`, `toSideline(p, key)`, `fit(p, slotCount)`, `land(p, key, slotCount, swapOut, preferredSlot?)`, `close(p, key)`, `focus(p, key)`, `onField(p, key)`.
  - Each returns `{p, refused?: string}`.

- [x] **Step 1:** Write tests:
  - `grid` for every built-in at 1600×900, 1200×760 and 500×900. Auto picks 3×2, 2×2 and 1 column respectively.
  - `validLayout` rejects each bad case in Review Focus 4, and sorts zones.
  - `addZone` replaces overlaps. `setTrackCount` clips spans. `resizeTrack` clamps at 0.2.
  - `promote` uses the first empty slot. A full field evicts the oldest-focused session, never a pinned or the focused one. All pinned refuses. Manual mode refuses on a full field.
  - `place`: a field-to-field drop swaps, a sideline drop onto an occupied slot sends the occupant to the sideline (and unpins it), and dropping onto your own slot does nothing.
  - `fit(4→2→4)` restores the bumped sessions to their old slots first (Review Focus 2).
  - `land` prefers `preferredSlot` when it's empty.
  - `close` leaves the slot empty.
  - Waiting order over sideline sessions is covered by `nextWaiting` in `tiles/waiting.ts` (Review Focus 5).
- [x] **Step 2:** Run `cd web && npx vitest run src/layout`. Expected: FAIL, because the modules are missing.
- [x] **Step 3:** Implement. All functions are pure and return new objects.
- [x] **Step 4:** Run `npx vitest run && npx tsc -b`. Expected: all pass.
- [x] **Step 5:** Commit `v0.5.0: layout and placement model`.

### Task 2: LayoutStore and the desktop API (Python)

**Files:**
- Create: `mainframe/layouts.py`
- Modify: `mainframe/desktop_api.py`, `mainframe/__main__.py` (construct the store next to `ProjectStore`)
- Test: `tests/test_layouts.py`, `tests/test_desktop_api.py`

**Interfaces (produces):**
- `LayoutStore(path).load() -> dict` always returns the full Global Constraints shape, with defaults filled in.
- `LayoutStore.save(state: dict) -> dict` validates, writes atomically (temp file + replace, under a lock like `ProjectStore`) and returns what it stored.
- `DesktopApi.layouts() -> dict` and `DesktopApi.save_layouts(state) -> dict`.
- The TS side: `window.pywebview.api.layouts()` and `save_layouts(state)`.

- [x] **Step 1:** Write tests:
  - A missing file returns defaults (`active: "auto"`, `sidelineOpen: true`, `swapOut: "auto"`).
  - Corrupt JSON returns defaults.
  - Each invalid custom layout from Review Focus 4 is dropped, and the valid ones are kept.
  - An `active` that names an unknown id falls back to `"auto"`.
  - `slots` and `pinned` keys are normcased, and entries of the wrong type are dropped.
  - A save followed by a load round-trips.
  - A save keeps the old file intact if the write fails.
- [x] **Step 2:** Run `.venv/Scripts/python -m pytest tests/test_layouts.py tests/test_desktop_api.py -q`. Expected: FAIL.
- [x] **Step 3:** Implement. The Python validation mirrors `validLayout`'s rules.
- [x] **Step 4:** Run the full `pytest -q`. Expected: all pass.
- [x] **Step 5:** Commit `v0.5.0: layout store`.

### Task 3: Field and sideline

**Files:**
- Create: `web/src/field/Sideline.tsx`, `web/src/field/Sideline.css`, `web/src/field/shortcuts.ts` (+ `shortcuts.test.ts`), `web/src/field/fieldState.ts` (+ test)
- Modify: `web/src/App.tsx`, `web/src/tiles/Tile.tsx`, `web/src/tiles/Tile.css`, `web/src/index.css`, `web/src/tiles/views.ts`
- Remove: `web/src/tiles/columns.ts` and its test, the S/M/L size segment, and the old drag-to-swap ghost. `sizes.ts` keeps its pty helpers.

**Interfaces:**
- Consumes Task 1's placement and `grid`, and Task 2's API.
- `matchShortcut(e: {key, ctrlKey, shiftKey, altKey, metaKey}): Action | null`.
  - `Action` is `"sideline" | "gallery" | {layout: n} | "nextWaiting" | "newSession" | "closeView"`.
- `renderOrder(tiles, placement): key[]` returns open order, unchanged by placement (Review Focus 1).

- [x] **Step 1:** Write tests:
  - `matchShortcut` maps every Global Constraints shortcut and returns null for Ctrl+B, Ctrl+L, Ctrl+1 and Ctrl+Shift+X (Review Focus 3).
  - `renderOrder` is stable across promote, place and toSideline.
  - `fieldState` derives `{dock: "left"|"top", fieldSize}` from the window size and the sideline's open state (640 px rule, 170/34 px).
- [x] **Step 2:** Run the tests and watch them fail.
- [x] **Step 3:** Implement:
  - **The field:** a CSS grid from `grid(...)`. Every Tile is rendered in `renderOrder`. A field tile gets `gridArea`; a sideline tile gets `data-benched` (hidden, `TerminalPane` stays mounted).
  - **Empty slots** show "Empty slot — drag a session here from the sideline".
  - **The sideline:** chips (color bar, status dot, name), the waiting pulse and sort, collapse with the slide, the title-bar toggle with the badge, and "Everyone is on the field".
  - **Tile header:** ▾ (to the sideline) and 📌 (pin). The view switch is Terminal or Conversation (the old M view) and replaces S/M/L.
  - **Ctrl+J** promotes the next waiting session, sideline included.
  - **New sessions** use `land` with the folder's saved slot. Closing a tile leaves its slot empty.
  - **Pop-out and full screen** on a sideline session promote it first.
  - **Saving:** load the state on mount, and save it on every change to the layout, sideline, swap-out, slots or pins (debounced 300 ms).
  - **The Auto window resize** calls `fit` when the slot count changes.
- [x] **Step 4:** Run vitest, `tsc -b`, `npm run build` and pytest. Expected: all pass.
- [x] **Step 5:** Check in a headless Chromium you launch yourself, against a stub hub or the built page.
  - With 10 sessions: click to promote and Ctrl+J, collapse and reopen, and sideline a session then bring it back.
  - Check that `TerminalPane` mounts exactly once per session; count it in the console.
  - Check that each terminal gets at most one pty resize per move.
- [x] **Step 6:** Commit `v0.5.0: field and sideline`.

### Task 4: Drag and drop and motion

**Files:**
- Create: `web/src/field/dnd.ts` (+ test), `web/src/field/motion.ts`
- Modify: `web/src/App.tsx`, `web/src/field/Sideline.tsx`, `web/src/tiles/Tile.tsx`, CSS

**Interfaces:**
- `dropLabel(placement, dragKey, slot, names): "" | "Place here" | "Swap with <name>"`.
- `move(fn, {over, under})` runs `fn` inside a view transition, with the shuffle styles for `over`/`under` and the landing glow. It's instant when motion is reduced.

- [x] **Step 1:** Write tests for `dropLabel` covering all cases, including a drop onto your own slot (empty label).
- [x] **Step 2:** Run the tests and watch them fail.
- [x] **Step 3:** Implement:
  - Grabs: a tile header or a chip (HTML5 drag and drop).
  - Targets: slots, with the dashed label, and the sideline, for a field tile.
  - Drags are disabled while something is popped out or full screen.
  - Each session has its own `view-transition-name` on both its tile and its chip.
  - Use `move` for promote, place, toSideline, layout switches and close.
  - Live-status re-renders must not cancel a drag in progress.
  - If live terminals flicker during the morph in WebView2, give terminals a crossfade instead (spec §8a). Note which in the report.
- [x] **Step 4:** Run vitest, `tsc -b`, the build and pytest. Expected: all pass.
- [x] **Step 5:** Run headless Chromium checks: every drop case from spec §4 gives the right placement, and nothing errors.
- [x] **Step 6:** Commit `v0.5.0: drag and drop, card-shuffle swap`.

### Task 5: Layout gallery, editor and switching

**Files:**
- Create: `web/src/layout/Gallery.tsx`, `web/src/layout/Editor.tsx`, `web/src/layout/layout.css`
- Modify: `web/src/App.tsx` (the title-bar "Layout: <name> ▾" button, shortcuts, toast); version files

**Interfaces:** consumes Task 1's editor operations, `validLayout` and `BUILTINS`, and Task 2's save call.

- [x] **Step 1:** Write tests for any new pure helpers, for example the gallery order and `nextCustomId`. The editor operations were tested in Task 1.
- [x] **Step 2:** Run the tests and watch them fail.
- [x] **Step 3:** Implement:
  - **The gallery modal:** cards with mini previews, the active one highlighted. ✎ edits a custom layout, or edits a copy of a built-in. 🗑 deletes a custom layout; if it was active, the layout falls back to Auto. "+ New layout".
  - **The editor:** a name field, column and row steppers (1–6), drag across cells to make a zone, ✕ removes a zone, drag the dividers, Fill every cell / Clear / Even sizes, and "Save and use" (refused with no zones).
  - **Switching:** Ctrl+Alt+1–9 and the gallery. The switch runs through `fit` and `move`, and a toast shows the layout name.
  - **Swap-out:** the auto/manual setting sits in the gallery footer.
  - **Version bump** to 0.5.0.
- [x] **Step 4:** Run vitest, `tsc -b`, the build and pytest. Expected: all pass.
- [x] **Step 5:** Run headless Chromium checks:
  - Make a custom layout.
  - Reload, and check that it and the placement persist through the stub API.
  - Delete it while it's active, and check that the layout falls back to Auto.
- [x] **Step 6:** Commit `v0.5.0: layout gallery and editor`.

### Task 6: Acceptance and merge

- [x] **Step 1: Hands-on with the user (v0.5.0):**
  1. 5+ sessions: click to promote, Ctrl+J, and pin. Scrollback survives every move.
  2. Drag a chip to an empty slot and onto an occupied one, then swap two field tiles. The card shuffle plays, and live terminals don't flicker.
  3. Collapse and reopen the sideline. The waiting badge appears while it's collapsed.
  4. Switch the built-ins, including Quad + bar + side, and make, edit and delete a custom layout.
  5. Resize and dock the window: Auto adapts, bumped sessions return, and custom layouts hold.
  6. Restart Mainframe. The layout, the sideline state, the pins and the slot each folder used come back.
- [x] **Step 2:** Record "Plan 5 acceptance" in `docs/spike-results.md`, and move the deferred minor issues to `docs/followups.md`. Commit.
- [x] **Step 3:** Merge per the D:\Git rules, rerun the tests, then delete the branch and the plan workspace.
