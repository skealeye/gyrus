# Plan 1 spike results

**Verdict: GO** (user, 2026-10-27). Typing feels good. Resizing stuttered until the 120 ms settle fix and is now fine. Items 4, 5, 6 and 9 weren't reported individually; the user approved GO.

Setup: Windows 11, Python 3.14.3, Claude Code 2.1.312, pywinpty 3.1.1, pywebview (WebView2), xterm.js with the WebGL renderer.
Run with: `.venv\Scripts\python -m mainframe <folder>`. The web app must be built first: `cd web && npm run build`.

| # | Check | Result | Notes |
|---|---|---|---|
| 1 | Typing latency: no lag compared with Windows Terminal | ✅ user | "typing feels good" |
| 2 | Colors, bold/dim and box-drawing match | — not reported | The welcome screen, mascot, separators and colored status line all render (screenshot, 2026-10-27). |
| 3 | Resizing the window reflows Claude's UI | ✅ user | It stuttered during a drag; fixed by resizing 120 ms after the size settles. Retested OK. |
| 4 | Keys: Esc interrupts, Ctrl+O toggles detail, Shift+Enter makes a new line, paste works | — not reported | |
| 5 | Scrollback holds a long session, and a test-run flood doesn't freeze the window | — not reported | The backend side is proven: a 20 000-line flood arrives complete and in order (`test_flood_output_order_preserved`). |
| 6 | Hand-typed `/model`, `/effort high`, `/rc` then `/rc` work | — not reported | |
| 7 | `%APPDATA%\Mainframe\spool.jsonl` receives the hooks | ✅ | SessionStart hooks and status-line JSON arrived from 3 sessions. |
| 8 | OldApp is unaffected | ✅ | OldApp's DB recorded all 3 Mainframe sessions, so the `--settings` hooks run alongside the global ones. OldApp's status line shows inside Mainframe. |
| 9 | Permission flow: a Notification `permission_prompt` arrives | — not reported | Not seen yet, because the user's sessions run in bypass-permissions mode. Press Shift+Tab to leave bypass mode, then ask Claude to run a command. PreToolUse was dropped in the review fix pass (see below). |

## Findings during the spike

- **ConPTY keeps delivering output for about 5 s after the child process exits.** Treating "process exited" as "done" lost about a third of a fast flood. Sessions now end only once all output is drained (`PtySession.finished`).
- **Launching Mainframe from inside a Claude terminal** passed `CLAUDE_CODE_CHILD_SESSION` to the new session, and Claude then turned transcript saving off. Mainframe now strips the parent session's markers (`launcher.session_env`).
- **OldApp's status line prints its "·" separator as a Windows-1252 byte (0xB7).** Claude shows that byte as "�", inside Mainframe and almost certainly in plain CMD windows too. Mainframe now forwards the status line byte for byte. The fix belongs in OldApp, which should print UTF-8.
- **pywinpty 3.1.1 works on Python 3.14.** That early stack risk is cleared.
- **Claude Code runs hook and status-line commands through Git Bash on Windows.** A probe hook expanded `$BASH_VERSION` but not `%COMSPEC%`. The user's own status line is now run through the same bash.
- **Each hook costs about 0.5–0.8 s,** because Python starts from the venv on the D: share. PreToolUse fires before every tool call, so it was removed: it would make every tool call slower than in a plain window. The permission-card plan has to find a cheaper route, such as the `PermissionRequest` event (it fires only when a permission is needed) or a compiled bridge on local disk (plan 9 packaging).
- **Reloading the page (F5) used to leave the old Claude session running invisibly.** The hub now ends a connection's sessions when that connection drops.

## Plan 2 acceptance (tiles, status, alerts), 2026-10-27/28

The user tested three rounds (v0.2.0 → v0.2.3) and approved the merge.

| Check | Result | Notes |
|---|---|---|
| Multiple sessions, names and colors | ✅ | Used during all three rounds. |
| Ctrl+J next waiting | ✅ | Did nothing visible at first; v0.2.1 added the "No sessions waiting" toast and the focus bounce. |
| Ended session | ✅ | "Session ended · Restart · Close tile" overlay (v0.2.1). Confirmed on a fresh window in v0.2.2. |
| Focus visibility | ✅ | Focus ring, dimming of other tiles, focus bounce (v0.2.1). The bounce was toned down 20% in v0.2.3. |
| Button press bounce | ✅ | Invisible at first because Windows "Animation effects" is off on this PC. Mainframe now has its own motion setting, defaulting to on (v0.2.2). |
| Integrated folder picker | ✅ | Replaces the Windows dialog: Recent, Browse, filter, keyboard (v0.2.2). |
| Working / Your turn / permission pills | — not reported individually | Covered by automated tests; the user approved the merge. |
| ✕ on a busy session asks first | — not reported individually | Added in v0.2.1. |

## Plan 3 acceptance (tile views), 2026-10-28

The user tested v0.3.0 and v0.3.1 and approved ("that works for now").

| Check | Result | Notes |
|---|---|---|
| Right-click rename / recolor / open folder, saved across launches | ✅ | |
| S/M/L, M conversation and Enter submit | ✅ | Enter-submit fix came from the final review (v0.3.0). |
| Pop-out and full screen, Shift+Esc | ✅ | Esc still goes to Claude. |
| Focus after closing a tile | ✅ v0.3.1 | Going 3 → 2 tiles glitched: the focus bounce grew the tile past its grid cell, a scrollbar flashed, and every terminal resized. The bounce is now a dip, and unchanged sizes are no longer sent. |
| Drag a tile | ✅ v0.3.1 | Dropping on a tile now swaps the two, with a "Swap" highlight on the target. |
| Layout | deferred | 3 large tiles wrap to a second row, leaving a quarter of the window empty. Auto-fill by tile count goes to the predefined-layouts plan. |

## Plan 4 acceptance (controls and usage meters), 2026-10-28

The user tested v0.4.0 through v0.4.7 and approved ("i think its ok for now").

| Check | Result | Notes |
|---|---|---|
| Top-bar meters match OldApp | ✅ | Same `rate_limits` source. |
| Model and Thinking, pending while busy | ✅ v0.4.3 | Both change this session only, through the picker with `s` (`/model <arg>` and `/effort` save a global default). Pending is read from Claude's prompt box (v0.4.2). The "Switch model?" dialog is answered. |
| Verbose | ✅ v0.4.3 | Ctrl+O hid the prompt, so Verbose now restarts the session with `--resume <id> --verbose`; the conversation carries on. |
| Send and Cancel | ✅ v0.4.1 | The input bar was dropped on L, pop-out and full screen: you type in the terminal. Cancel sits in the controls row. |
| Satellite on/off, new session starts remote-on | ✅ v0.4.1 | Off picks "Disconnect this session" in Claude's panel; state follows Claude's confirmation text. |
| Stats line | ✅ v0.4.6 | Shortens in steps to fit narrow tiles. |
| /resume and /clear | ✅ v0.4.4 | They no longer show the ended overlay; a tile ends only when Claude exits. |
| Focus bounce | ✅ v0.4.4 | Cut 50%, then another 20%. |
| Window resize | ok for now, v0.4.7 | Tiles jumped at the column breakpoints. Columns now follow the open tiles, so a lone tile fills the width. Two tiles still switch from side by side to stacked below 600 px. The user wants predefined layouts (like FancyZones) next. |

## Plan 5 acceptance (field, sideline and layouts), 2026-10-29

The user tested v0.5.0 through v0.5.5 and approved ("looks good").

| Check | Result | Notes |
|---|---|---|
| Open, minimize, pin, Ctrl+J; scrollback survives moves | ✅ | Every terminal stays mounted; WebGL only while a tile is shown (blank terminals past ~16 sessions fixed in the final review). |
| Drag and drop, card-shuffle swap | ✅ | |
| Collapse the minimized-sessions panel, waiting badge | ✅ v0.5.2 | Icon-only toggle. The user's "field"/"sideline" were explanation terms only, so the UI says open/minimize. |
| Built-in and custom layouts, gallery and editor | ✅ | Swap-out auto/manual explained. |
| Resize and dock, Auto adapts | ✅ | A shrink bumps the session used longest ago, never the focused, pinned or full-screen one first. |
| Restore on restart | ✅ | An unreadable layouts.json is retried, never overwritten with defaults. |
| Narrow tiles | ✅ v0.5.3 | The controls row wraps instead of clipping. |
| Fill empty slots | ✅ v0.5.3 | New setting, on by default: sessions stretch into empty slots; real slots show during a drag. |
| Motion | ✅ v0.5.5 | Open/minimize bounce cut 20%. Moves never scale terminal pictures (v0.5.4 made text look magnified); only minimizing shrinks a tile whole. |

## Plan 6 acceptance (Catch up), 2026-10-29

The user tested v0.6.0 through v0.6.3 and approved ("that works for now").

| Check | Result | Notes |
|---|---|---|
| Ctrl+Shift+K overview: needs-you first, last question and answer | ✅ | Served from cached summaries; a second read 1.5 s after Stop catches late transcript writes. Plain Ctrl+K/Ctrl+H stay with Claude. |
| NEW since you last looked | ✅ | Seeded on first sight; cleared by keyboard focus or opening from Catch up, never by selection. |
| Filter across everything asked | ✅ v0.6.1 | "Searching…" while histories load; skills and custom slash commands are their own questions. |
| History in place, jump to a question | ✅ | Expanded card keeps its row, others slide; the terminal scrolls to the question or a toast says it's gone. |
| Open / Pop out, List view | ✅ | |
| Narrow tiles | ✅ v0.6.2 | Header buttons fold into ⋯; full screen and ✕ separated by a divider. |
| Too-small tiles | ok for now, v0.6.3 | A session is minimized when its slot is under 200×140 px and returns when it fits. 320×220 was too eager. |

## Plan 7 acceptance (persistence), 2026-10-29

| Check | Result | Notes |
|---|---|---|
| Reopen restores layout and conversations | pass | Accepted in v0.7.1 |
| Minimized sessions stay minimized after reopen | pass | |
| Missing folder shows a tile instead of failing | not tried yet | |
| Close dialog: keep / close all / remember / working warning | pass | Remember had no visible way back in v0.7.0 (note closed after 8 s, none when nothing restored); fixed in v0.7.1 |
| Close dialog doesn't replay its animation when clicking options | not tried yet | |
| "Ask me again" on close | pass | v0.7.1 |
| Second launch hands off to the running window | pass | Via Mainframe.bat |
| Outside card: bring-in + reminder | not tried yet | |
| Catch up's outside cards arrive without stray sliding of other cards | not tried yet | |
| Picker: resume / open / outside tags and search | not tried yet | |

Also found in acceptance: launching with `pythonw` (Mainframe.bat) made console windows flash on open and close, because hooks ran under pythonw.exe. Fixed in v0.7.1 (hooks use python.exe; bridge processes use CREATE_NO_WINDOW).

## Plan 8 acceptance (agents), 2026-10-29

Status: accepted by the user on 2026-10-30 ("agent test is working"); rows below not individually tried are marked so.

| Check | Result | Notes |
|---|---|---|
| Chip count on tile and top bar | pass (agents test) | |
| List shows task, type, time, doing-now | pass (agents test) | |
| Background command row | pass (agents test) | |
| Finished rows slide off | not tried yet | |
| Chip hides at 0 | not tried yet | |
| /clear keeps background rows | not tried yet | |
| Narrow tile folds into ⋯ "Agents (N)" | not tried yet | |
| Top-bar row click jumps to the session | not tried yet | |
| No flicker or re-animation while updating | not tried yet | |
| A real workflow run shows as one row | not tried yet | Launch shape was modeled, not observed |
| Foreground agent appears and leaves | not tried yet | Found from the session's subagents folder (SubagentStart was never seen firing) |
| Background agent ends and leaves | not tried yet | Ends by meta `finished` or its task notification (task id = agent id) |
| Stopped background command leaves | not tried yet | TaskStop sends no notification; its result ends the row |
| End notice while Claude is busy removes the row | not tried yet | The notice is written only as a queued attachment / queue-operation line |

## Plan 9 acceptance (settings), 2026-10-30

Status: accepted by the user on 2026-10-30 ("eveything else passes too").

| Check | Result | Notes |
|---|---|---|
| Each built-in theme, incl. GitHub Light and Solarized Light | pass | Terminals and Catch up readable |
| Hover preview, then leave/Esc restores | dropped | User asked for click-to-apply instead (v0.9.1) |
| Duplicate and edit, rename, delete, import, export | pass | Export download not yet tried in the real window |
| Title-bar theme chip | removed | User: switching from Settings is enough (v0.9.4) |
| Accent override survives theme switch; Theme accent hands back | pass | |
| Interface font, text size, terminal font and size | pass | |
| Ctrl+scroll zooms one tile; Ctrl+0 resets | pass | |
| Windows Terminal scheme import | pass | |
| Frame, corners, density, alert style, animations | pass | |
| Pulse duration, sound, taskbar flash | pass | Flash and Web Audio not yet tried in the real window |
| Close choice in Settings matches the close dialog | pass | |
| New sessions start in a fixed folder | pass | |
| Shortcuts list | pass | |
| No flash of the default theme at launch | pass | |

## Plan 9b acceptance (snippets), 2026-10-30

Status: accepted by the user on 2026-10-30 ("eveything else passes too").

| Check | Result | Notes |
|---|---|---|
| send | pass | |
| insert | pass | |
| disabled on permission | pass | |
| project vs global order | pass | |
| new/edit/reorder/delete+undo | pass | |
| seed snippet | pass | |
| Esc closes list without reaching Claude | pass | |
| Snippet refused on a question (AskUserQuestion) and the folder-trust prompt | pass | screen check |

## Plan 10 acceptance (Codemander), 2026-10-30

Status: accepted by the user on 2026-10-30 ("this is complete").

| Check | Result | Notes |
|---|---|---|
| Rename and data carried over | pass | |
| Logo pick | pass | |
| Claude Code missing screen | pass | |
| Installer: Start menu, desktop opt-in, right-click opt-in | pass | The command checkbox was dropped in v1.0.2. |
| Right-click on a folder and on a folder background | pass | |
| `codemander` in the Explorer address bar, cmd and Win+R | dropped | dropped by the user on 2026-10-30 after the address-bar launch didn't work: "still not working lets drop this feature the right click open in codemander is fine". The installer now only cleans up old installs. |
| Toggles in Settings | pass | |
| SmartScreen first run | pass | |
| Upgrade over the top keeps data and opt-ins | pass | |
| Uninstall with keep and with delete | pass | |
| Update note (once the repository is public) | pass | |
| No console flashes | pass | |
| Interactive installer paths: close-Codemander prompt, delete-data question, upgrade over older version | pass | |
| Live session in the installed app: hooks update the tile status | pass | |
