# Auto-resume Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** A session stopped by the 5-hour or weekly usage limit carries on by itself once the limit lifts. Per-session
switch "Auto-resume" (default on), remembered across restarts and Sleep.

**Spec:** docs/superpowers/specs/2026-12-29-auto-resume-design.md

**Found while building (Claude Code 2.1.358):**
- `autoContinueAtUsageLimit` is honoured from the per-session `--settings` file: with it set there (true or false),
  `/config` no longer offers "Continue automatically at usage limit" (the flag file pins it). A change to the file
  while the session runs is not picked up. So the file sets it at launch, and a switch turned off on a running session
  uses the Esc fallback when the wait starts (only with an empty prompt).
- With the switch on, the key is left out of the file (Claude Code's own default, or the user's own setting, applies).

**Architecture:** Pure rules in `gyrus/autoresume.py` (limit stop, reset time from Gyrus's limits, fallback time, the
screen line of Claude Code's wait, whether the prompt is free). The hub keeps per-session state: switch, whether Claude
Code's own continue was on at launch, the current wait (`at`, `by` claude|gyrus), a skip note and the fallback timer.
`StopFailure` (error `rate_limit`) starts a wait; Notification `quota_auto_resume_fired` ends it;
`quota_auto_resume_stale`/`_disabled` (switch on) schedule Gyrus's fallback, as does a backstop 5 min after the reset
when Claude Code's wait never ends (no notice came). Gyrus never types with no prompt box on screen (a menu is open). The `controls` message carries
`autoResume`, `resumeAt`, `resumeBy`, `resumeNote`; `control{kind:"autoresume"}` flips the switch; spawn takes
`autoResume`; restore and sleep records carry `autoResume` (only false is meaningful).

## Global Constraints
- Version 1.0.43 in gyrus/__init__.py, pyproject.toml, tests/test_app.py, web/package.json, web/package-lock.json (top
  two), web/src/version.ts; commit subjects start `v1.0.43: `.
- Gyrus types `resume` + Enter only when: the session is alive, the switch is on, state idle/your_turn, the prompt box
  is empty, nothing mid-submit. Otherwise it skips and says so on the tile.
- The timer is cancelled by any keystroke into the session, the switch going off, the session ending, sleeping or
  restarting. No staggering. No resume for other errors.

## Review Focus
- The timer never types into a busy, typed-in, sleeping or closed session.
- Switch off truly stops resumes (Gyrus's and, via the file or Esc, Claude Code's).
- Restart (Verbose, tile Restart), restore and Sleep/Wake keep the switch.
- "Resuming at 3:45pm" / "Resuming Tue 9:00am" in local time; the day shown only when the reset isn't today.

---

### Task 1: Pure rules and status
**Files:** gyrus/autoresume.py, gyrus/status.py, gyrus/bridge/settings.py, gyrus/launcher.py, tests/test_autoresume.py,
tests/test_status.py, tests/bridge/test_settings.py, tests/test_launcher.py
- [x] Tests: limit stop only for StopFailure `rate_limit`; reset time picks the window at 100 % (the later if both),
  else the soonest future reset, None when unknown; fallback time = max(reset, now) + grace; wait line detected on
  screen; StopFailure ends the turn (your_turn), `quota_auto_resume_fired` → working; StopFailure registered as a hook;
  `auto_resume=False` writes `autoContinueAtUsageLimit: false`, on leaves the key out.
- [x] Implement; pytest green.

### Task 2: Hub
**Files:** gyrus/server/hub.py, gyrus/server/protocol.py (doc), gyrus/sessions.py, tests/server/test_hub_autoresume.py,
tests/test_sessions.py
- [x] Tests: spawn `autoResume:false` launches with `auto_resume=False`; controls report the switch and the wait;
  a limit stop shows `resumeAt`/`resumeBy`; stale → Gyrus types `resume` then Enter at the time when idle and empty;
  skipped (note) with text in the box or while working; a keystroke, switch off, or forget cancels the timer; switch off
  during Claude Code's wait sends Esc only with an empty prompt; records (restore file, sleep) carry `autoResume`.
- [x] Implement; pytest green.

### Task 3: UI
**Files:** web/src/net/hubClient.ts, web/src/tiles/resume.ts (+test), web/src/tiles/Tile.tsx, web/src/tiles/StatusPill.tsx,
web/src/field/sleep.ts, web/src/field/Sideline.tsx, web/src/persist/restore.ts, web/src/App.tsx, web/src/TerminalPane.tsx
- [x] vitest: `resumeLabel` (today / another day / 12 am-pm edges), skip-note text; chipMenu has the Auto-resume
  checkbox; readRestore/resumeOf keep `autoResume: false`; hubClient parses the new controls fields and sends
  `autoResume` on spawn.
- [x] Tile ⋯ menu and sideline right-click: "Auto-resume" checkbox (asleep tab: edits its record); pill shows the wait
  or skip; restart, wake and restore pass the switch; auto-sleep skips a session waiting to resume.
- [x] tsc + vitest + pytest green; version bump; guide updated and PDF rebuilt; commit.
