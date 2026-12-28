# Sideline sleep Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Sleep a session (its Claude process tree exits, the tab stays in the sideline), wake it with `--resume`, auto-sleep idle sideline sessions, and keep sleepers asleep across restarts.

**Architecture:** A sleeping tab is a `TileSpec` whose `saved` record carries `asleep: true, sleptAt` (ms). It has no `<Tile>` (so no terminal, no spawn) and is left out of the field placement; the snapshot writes it as a `{saved}` item, so the restore file keeps it and `planRestore` never spawns it. The hub gets a `sleep{sid,req}` message: it answers `slept{req,record}` (cwd, claudeId, model, effort, verbose) and ends the session the way `forget` does (the PTY's job object kills only that session's tree). Wake = a fresh `Tile` generation with `resume` from the record, promoted to the field.

**Tech Stack:** Python 3 hub (websockets, pytest), React + TS (vitest).

**Spec:** docs/superpowers/specs/2026-12-20-sideline-sleep-design.md (layout: docs/design/prototypes/sideline-sleep.html, variant C)

## Global Constraints
- Version 1.0.37 in gyrus/__init__.py, pyproject.toml, tests/test_app.py, web/package.json, web/package-lock.json (top two), web/src/version.ts; commit subjects start `v1.0.37: `.
- Busy = working, permission, or agents running: manual Sleep confirms in-app (never `window.confirm`); auto-sleep skips.
- Auto-sleep delays: 15m / 30m / 1h / 2h / off, default 30m. Only sessions off the field, state `idle` (not `your_turn`, `permission`, `working`, `starting`, not ended), no agents.
- Age label: `now` (< 1 min), `40m`, `2h`, `3d`. Asleep sorted most recently slept first.
- Waiting badge, Catch up and Ctrl+J ignore sleepers (they have no sid, so no status).

## Review Focus
- A session that ends on its own stays an ended tile, never becomes asleep (only `sleep` marks a tab asleep).
- Restore: a record with `asleep: true` is never spawned and doesn't count in "Picked up N sessions".
- Auto-sleep never fires for a busy or waiting session, nor one on the field / popped out.
- Sleep with no Claude id yet: the tab sleeps; Wake starts fresh in the folder (nothing to resume).
- Wake with a missing transcript: the tile shows "Can't reopen" with a Wake fresh button and a toast.

---

### Task 1: Hub sleep message and asleep records
**Files:** gyrus/sessions.py, gyrus/server/hub.py, gyrus/server/protocol.py (doc), tests/test_sessions.py, tests/server/test_hub_persist.py
- [x] Tests: `valid_session` keeps `asleep: True` + numeric `sleptAt` (drops a non-bool asleep / non-number sleptAt record; a record without asleep has no such keys); hub `sleep` answers `slept` with the record (cwd, claudeId, model, effort, verbose), ends the session (sid gone from `sessions`/`statuses`), is quiet for another connection's sid (record null, session kept), and works for an ended session.
- [x] Implement `_record_for(sid, place)` (shared with `_records`), `sleep` dispatch before the unknown-session check, `_clear_agents` then `_end`, `_persist_soon`.
- [x] pytest passes; commit.

### Task 2: Pure sleep logic (web/src/field/sleep.ts)
**Produces:** `type AutoSleep = "15m"|"30m"|"1h"|"2h"|"off"`, `autoSleepMs(a): number|null`, `sleepBusy(status, agents): boolean`, `autoSleepDue({status, agents, onField, now, delayMs}): boolean` (now in ms, status.since in s), `sleepAge(ms): string`, `asleepOrder(items: {key, sleptAt}[]): number[]`, `chipMenu(asleep: boolean): MenuEntry[]` (ids `open|sleep|close` / `wake|fresh|close`, `divider` before close).
- [x] vitest for each (eligibility table, timing boundary, sort, labels at 0/59s/40m/2h/3d, menu ids/order); implement; commit.

### Task 3: Settings + restore plumbing
**Files:** web/src/theme/settings.ts (`autoSleep`, default `30m`), web/src/settings/SessionsCard.tsx (segmented "Put idle sessions to sleep after"), web/src/net/hubClient.ts (`SavedRecord.asleep?/sleptAt?`, `sleep(sid): Promise<SavedRecord|null>`), web/src/persist/restore.ts (`readRestore` keeps asleep/sleptAt; `planRestore` returns `asleep` tiles not in open/minimized/pinned/focus; `openFolderTarget` prefers awake tiles).
- [x] vitest: readSettings default/validation; readRestore asleep fields; planRestore leaves sleepers out of open/focus and keeps them in tiles with `asleep`; hubClient sleep resolves record / null on disconnect; commit.

### Task 4: UI — sideline, menus, wake/sleep, auto-sleep
**Files:** web/src/field/Sideline.tsx + Sideline.css (Active label, asleep zone pinned bottom with divider + "Asleep N", 24 px rows, 3 px bar, moon, age; top dock: divider then sleepers at the end; right-click menu via HeadMenu at a point + in-app confirm popover), web/src/tiles/HeadMenu.tsx (`divider`), web/src/tiles/Tile.tsx (⋯ always shown with Sleep; busy → tile-confirm bar; gray tile Wake fresh button; `woke` prop), web/src/App.tsx (sleepKey, wakeKey(fresh), close asleep tab, auto-sleep ticker, snapshot includes sleepers, restore seeds sleepers).
- [x] tsc + vitest + pytest green; tick; commit with version bump to 1.0.37.
