# Auto-resume after a usage limit (short design)

## Intent
When a session stops because the 5-hour or weekly usage limit is reached, it should carry on by itself once the limit
lifts, picking up exactly where it paused, as if the user had typed "resume". Long work keeps going while the user is
away, without coming back to nudge each tile.

## What already exists
- **Claude Code 2.1.234+ does most of this itself** ("automatic continue", setting `autoContinueAtUsageLimit`, said to be
  on by default for subscription sessions). The terminal shows "Usage limit reached · limit resets 3:45pm /
  Continuing automatically at 3:45pm · esc to cancel", and at reset it prompts Claude to pick the task up.
- It gives up, and says so through the Notification hook, when:
  - `quota_auto_resume_stale`: the PC slept through the reset (it then waits for Enter);
  - `quota_auto_resume_disabled`: the reset is more than 24 h away (typical of the weekly limit), the continued task hit
    the limit again, or the setting is off.
- Gyrus already: passes each session its own settings file (`gyrus/bridge/settings.py`), receives Notification hooks,
  reads the 5-hour and weekly `resets_at` times from the status line (`gyrus/usage.py`), and types into sessions.

## Approaches
1. **Use Claude Code's feature; Gyrus switches it per session and covers its gaps.** (Chosen.)
2. Gyrus does it all: spot the limit, wait, type "resume", with Claude Code's feature off. Full control, but duplicates a
   feature Claude Code maintains and ties Gyrus to its wording.
3. Only show Claude Code's wait on the tile. Smallest, but weekly limits and sleeps still stall.

## Design
- **Per-session switch "Auto-resume"**, default **on** (matches Claude Code). In the tile's ⋯ menu and the sideline
  right-click menu; remembered with the session (across restarts and Sleep).
- **On**: Claude Code's own automatic continue does the normal case. The tile's status shows
  `Resuming at 3:45pm` (or `Resuming Tue 9:00am` for a weekly reset) while it waits.
- **Gyrus fallback**: when Claude Code gives up with `stale` or `disabled` (and the switch is on and the cause is the
  limit, not the user cancelling), Gyrus waits until the matching reset time it already knows, then types `resume` and
  Enter into that session. Only if the session is idle with an empty prompt at that moment; otherwise it skips and says
  so on the tile.
- **Off**: the session's settings file sets `autoContinueAtUsageLimit: false`. If Claude Code ignores that setting from
  a per-session file, Gyrus instead presses Esc to cancel the wait when it starts (only while the prompt is empty).
- **Sleeping or closed sessions** are not woken. A session that is asleep stays asleep.
- **No staggering**: all waiting sessions resume at the reset, as Claude Code itself does.

## Left to the builder
- Confirm whether `autoContinueAtUsageLimit` is honoured from the per-session `--settings` file, and whether a change
  takes effect without restarting the session; pick the Esc fallback only if needed.
- How Gyrus learns the wait started and its time (screen line, a hook, or the status-line `resets_at`), so the tile can
  show `Resuming at …`.
- Telling a limit-caused `disabled` apart from the switch being off.

## Non-goals
- No auto-resume for other errors (server errors, auth). No changing the user's global `~/.claude/settings.json`.
