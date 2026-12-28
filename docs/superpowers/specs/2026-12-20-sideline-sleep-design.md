# Sideline sleep (design)

## Why
Each live session costs about 600–700 MB (claude.exe plus a copy of every MCP server; measured 2026-12-20: ~9 GB for 12 sessions).
The user keeps sessions in the sideline as quick access to recent projects, not because they are in use. Sleep keeps
the tab and frees the memory. Idle sessions cost no tokens, so this is about memory, not usage.

## Goals
- **Sleep** a session: its Claude process (and MCP servers) exit, the tab stays in the sideline.
- **Wake** (click the sleeping tab): relaunch with `--resume <claudeId>` in the same folder and bring it to the field.
- **Wake fresh** (right-click): a new session in the same folder, no conversation history (cheap for a quick change).
- **Auto-sleep**: a session off the field that has been idle (not working, not waiting on you, no agents) for 30 min
  falls asleep. Settings: the delay (15 min / 30 min / 1 h / 2 h / off).
- Sleeping tabs survive app restarts asleep: "Picked up N sessions" does not relaunch them.

## Non-goals / anti-goals
- Never sleep a session that is working, has agents running, or needs permission without asking first
  (manual Sleep confirms; auto-sleep skips it).
- No token savings claimed: a wake resumes the full conversation (uncached on the first message).

## Layout (mockup: docs/design/prototypes/sideline-sleep.html, variant C, chosen)
- Sideline column: **Active** label and tabs at the top; a divider and an **Asleep** label with a count pinned to the bottom.
- Sleeping tabs are slim rows (24 px, no card, 3 px color bar, muted text), a moon instead of the status dot, and the
  time asleep on the right ("40m", "2h", "3d"). Hover shows a card background.
- Top dock (narrow window): sleeping tabs after a divider at the end of the row, same slim style.
- Right-click menus. Awake tab: Open, Sleep, divider, Close session. Sleeping tab: Wake, Wake fresh, divider, Close tab.
- The tile's ⋯ menu gets Sleep too (the tile leaves the field).

## Approaches
1. **Sleep = close the process, keep a tile record flagged asleep (chosen).** Reuses the hub's existing `--resume`
   spawn path (used by the Verbose restart and session restore) and the saved-session state.
2. Suspend the processes (Windows job suspend): frees no committed memory, and MCP connections would break. Rejected.
3. Close and keep a "recent projects" list instead of tabs: loses the per-conversation resume. Rejected.

## Left to the builder
How the asleep flag is stored in the restore state, the wake-error path (missing transcript → offer Wake fresh),
sort order inside Asleep (most recently slept first), and tests.
