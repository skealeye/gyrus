# Deferred follow-ups

Minor findings deferred during reviews. Later plans pick these up when they touch the same code.

## To research
- [x] **Voice control** ([design](superpowers/specs/2026-12-20-voice-control-design.md)): talk to sessions by name, hear when one finishes or needs you. Research before planning:
  - Is there an official way in? The Claude desktop app's "Talk to Claude" call (public beta, Code tab, announced 2026-12-15) may reach the CLI or gain an API; Claude Code's own `/voice` is dictation only (works in Gyrus tiles today, tap mode is hands-free sending).
  - Stop hook's `last_assistant_message` as the announcement source, instead of reading the transcript.
  - Local STT (faster-whisper on a desktop NVIDIA GPU) vs Claude's own dictation: latency, accuracy, install size.
  - Local TTS (Kokoro, Piper) vs Windows SAPI: voice quality, start-up latency, model size; download on first use vs bundle.
  - Mic capture in WebView2 (`getUserMedia` permission through pywebview) vs native `sounddevice`.
  - The design's open questions: sidecar process vs in-app deps, API key handling for the Haiku router/summarizer.
  - Done: see [Research findings (2026-12-20)](superpowers/specs/2026-12-20-voice-control-design.md#research-findings-2026-12-20). In short: no official API; Stop hook as the source; a sidecar running whisper large-v3-turbo on CUDA and Kokoro; `claude -p` for Haiku, so no API key.

## From Plan 1
- Per-session settings folders under %APPDATA%\Mainframe\sessions are never cleaned up.
- The status-line passthrough reads only ~/.claude/settings.json (ignores project statusLine and CLAUDE_CONFIG_DIR).
- pywinpty '0011Ignore' sentinel could leak into output (upstream; unlikely with blocking reads).

## From Plan 2
- lock-timeout fallback (append unlocked after 2 s) has no test
- SpoolTailer detects rotation only by size shrink
- parallel-append test doesn't verify 20 KB payload integrity
- on_hook assumes event is a dict (carried into Task 3: Hub must skip non-dict spool data)
- empty-string Stop message replaces previous message, untested
- since-preservation tested only for working→working; ended test bundles four functions
- ended session's status/owner/pump entries stay until disconnect; focus/dismiss after exit → "unknown session" error (carried into Task 4: client ignores that error for ended tiles)
- spool poll loop swallows exceptions without logging
- close() doesn't await cancelled tasks
- non-FileNotFoundError spawn failures arrive as error{sid:null} without req (carried into Task 4)
- test_input_answers_permission doesn't assert pty received input; duplicate asyncio import in test_hub.py
- spawn promises never reject on disconnect; post() after close queues forever (carried into Task 5: closed tile must unregister; disconnect notice already shown)
- no unsubscribe for onStatus/onAnyStatus/onDisconnect; lastStatus never pruned (carried into Task 5)
- TerminalPane doesn't dispose listeners on unmount; no test for status replay
- tile names derived from order; closing first same-folder tile renames a live tile
- grip shows grab cursor but no drag yet (drag is Plan 3)
- no component-level tests for TerminalPane/Tile cleanup; WebGL context per tile (~16 cap, DOM fallback)
- stray ", )" in tileModel.test.ts; loose forget-test comment
- no e.repeat / in-flight guard on Ctrl+N (could open repeated pickers)
- late status after closeTile can re-add an entry; redundant double client.focus on Ctrl+J; onSid writes ref map each spawn
- Restart via --continue may attach to another tile's conversation in the same folder or fail with no prior conversation, with no user notice
- after closing a tile, the newly focused tile gets the ring but not keyboard focus until clicked
- no focus trap in picker; breadcrumbs mis-split UNC paths; RecentFolders doesn't normalise trailing slashes; os.listdrives outside try; package-lock tinyglobby drift
- picker start-fallback can override a crumb click made during the initial load (stale vs failed not distinguished); no loading indicator during initial recent/start fetch
- Mixed arrow+Enter in one input chunk (paste) doesn't clear "Needs permission". Fix: strip escape sequences, then look for Enter/digit.
- After a disconnect, pills keep ticking and alerts keep pulsing; the spool is never trimmed; Esc interrupt leaves "Working" for ~60 s until idle_prompt.
- Free corner-resize of tiles is out of scope; S/M/L presets cover sizing (Plan 3).

## From Plan 3 (tile views)
- Layout: large tiles should fill the window by count (2 side by side, 3 across, 2×2); today the 3rd L tile wraps to a second row. Columns follow the tile count since v0.4.7; the rest goes with predefined layouts.
- ProjectStore setters don't type-check the folder; rename doesn't dedupe against other tiles; swatch aria-label is raw hex; right-click on the rename input opens the menu
- An early recolor before projects() loads can drop the saved name (shallow merge)
- Window blur no longer restores terminal focus; dismissMenu not memoized; dead "menu" branch
- Transcript: "[Request interrupted by user]" splits an answer; transcript_path from spool unvalidated; conversation_changed fetches not coalesced
- M box: IME isComposing not checked on Enter; bare Enter on an empty box is swallowed; 40 ms submit timer not cleared on unmount
- Ctrl+J onto an S/M tile focuses a hidden terminal; the full-screen waiting pill with nothing waiting shows a toast but stays full screen
- Grid reflows when a tile pops out (no placeholder); lone S tile ~246 px tall
- No toast when a project save is skipped after a read error
- Missing tests: Tile/App DOM wiring, Shift+Esc listener, app-level drag behaviours, post-spawn resize call site

## From Plan 4 (controls and usage meters)
- Flows depend on Claude Code v2.1.312 menu and message text (/model picker, Remote Control panel and messages); they fail safely if it changes. First-time remote consent dialog, "Default (recommended)" in a real session and `[1m]` ids with `--model` are unverified.
- Up-arrow/Tab recall or user-typed `/remote-control` isn't detected (satellite drifts); remote default saved at request time.
- share_5h keeps adding up across /resume; a stale session can swap a meter to an older window; _others_worked resets on records without five_hour.
- A partial rate_limits record replaces the whole Limits; _num accepts NaN/inf; "resets in 0m" under 60 s; U+202F risk in time strings; RemoteChip has no aria-label.
- Controls: a slash command may land in a local dialog after the 3 s hold; Enter inside the 40 ms window leaves the draft flagged until the next Enter; Hub.close() doesn't cancel refresh timers; _remote_default reads synchronously on the loop.
- After /exit the ended overlay waits for the process to exit (a few seconds).
- Tests: no Dropdown Esc or UsageMeter render tests; pending-dropped test reads private _queues; compose.test mid-file imports; test_flood_output_order_preserved, test_verbose_waits_for_claude_and_a_free_prompt and test_status_follows_spool_events are flaky on the NAS.
- Right-click on a full-screen dropdown opens the tile menu; an open menu may outlive an ended session.

## From Plan 5 (field, sideline and layouts)
- Motion: updateCallbackDone not caught if a move throws; a refused re-run inside a move still runs its after-step (focus can go to a minimized session); switching to the active layout starts a no-op transition; new sessions landing and resize bumps aren't animated; no window-level dragend safety net; a stale comment in motion.ts.
- Gallery/editor: focus drops to the page after 🗑; Esc or the backdrop discards an editor draft without asking; Enter ignores IME composition; divider math is ~2 px off (clientWidth).
- The tile menu's z-index sits above the layout modal.
- Saving: the debounced save may not reach Python on window close; a minimized session's unsent Conversation draft is lost; an exception inside the load step leaves saving off for the run; changes made before the saved state loads are overwritten by it.
- WebGL: after a context loss it is recreated on each resize (layouts with more than ~16 visible slots can churn); machines without WebGL collect failed addons; a newly shown tile draws with the DOM renderer until its resize settles.
- When fill is on, starting a drag snaps tiles back to their real slots without animation.

## From Plan 6 (Catch up)
- Summaries: a rapid /clear can briefly push the old transcript's summary; no summary read after an Esc interrupt (card shows no answer until the next prompt); `summary()` parses up to 200 exchanges per refresh.
- History: numbering restarts at #1 past 200 exchanges; a hub error leaves the spinner for the 8 s timeout; after a timeout the next request can get the older reply (FIFO waiters); tool counts in an expanded list can lag (cache key ignores them); `history` has no owner check.
- Transcript parsing: an unanswered skill followed by a local command is dropped; a trailing /help with no output shows briefly as an empty question; highlight ranges drift after characters whose lowercase is longer (e.g. "İ").
- hubClient promises stay pending on disconnect (pre-existing pattern).
- Layouts: between the 200×140 minimize point and 320×220, fixed layouts keep narrow tiles; a fixed layout whose slots are all too small leaves the area empty (suggested: fall back to Auto until it fits). "+ New session" is cut off in the title bar near 820 px. place() doesn't itself refuse a too-small slot.

## From Plan 7 (persistence)
- Two launches within about a second can both start (no lock while the first is starting); both would resume the same conversations.
- A tile whose Restart fails drops out of the restore file; a debounced save that fired but hadn't run when the connection closed is lost.
- A hung `layouts()` bridge call blocks restore (the 10 s fallback covers only a missing api).
- Spawning checks `isdir` / the transcript on the hub's connection loop; slow on a sleeping network share.
- New session: Enter on a folder row still browses into it (choose with Open or Ctrl+Enter); search/Show more sit inside the listbox role; Backspace on an empty search goes back even with a button focused.
- Close dialog: no focus trap; opening it closes other overlays, including an unsaved layout draft; "Change it later in Settings" before Settings exists.
- Catch up outside group: the reminder shows before the spawn succeeds; Up/Down into the group moves by column count.
- Transcript cache in `conversations.py` never evicts; a transcript whose `cwd` first appears after line 100 is skipped.
- Flaky: `tests/server/test_hub.py::test_spawn_resume_continue_passes_flag_to_factory` failed once under a full run (pre-Plan 7; its receive loop has no timeout).
- Not yet tried by the user: missing-folder tile, outside sessions in Catch up, the picker's resume list.

## From Plan 8 (agents)
- An agent continued with SendMessage after it finished isn't listed again (its id is marked done).
- Background commands started by a subagent aren't listed (their launch is in the agent's own transcript).
- Foreground metas from Claude Code 2.1.296 and older have no `finished` flag; such rows leave only on SubagentStop.
- Each agents message re-renders App and every Tile; memoize tiles if lag shows up.
- Small UI edges: a hidden chip keeps a stale bump; a list opened from ⋯ stays open if ⋯ disappears; new oxlint warnings (refs read in render, setState in an effect); no component tests for the chip and list.
- `clear()` lists the subagents folder on the hub loop under the agent lock.
- Workflow launch shape was modeled, not observed; check on the first real workflow run.

## From Plan 9 (settings)
- Terminals mounted before settings load start with default theme/size for a moment (one extra redraw); derive from the boot cache or wait for settings.
- Settings writes are separate calls and can land out of order (rename right after a token edit, two fast theme clicks); chain them in the provider.
- A failed settings write is silent; show the "Changes last until Mainframe closes" note.
- If the desktop API never arrives, settings never become ready; reuse the DESKTOP_API_WAIT_MS fallback.
- `--color-scheme` is derived but unused, so native selects, color inputs and scrollbars don't follow dark themes; add `:root { color-scheme: var(--color-scheme) }`.
- A picked accent used as text (Working, picker) can be faint on light themes; derive an `--accent-text`.
- With an imported Windows Terminal scheme, the 6 px terminal padding shows the theme's well color as a seam.
- The boot script in web/index.html repeats the style values from settings/styles.ts; keep them in step.
- The saved window background color applies from the second launch after a theme change.
- Smaller: guards miss template-literal font sizes and bare named colors in gradients; no audio unlock on first gesture; theme delete has no confirmation; export file name edge cases; ALLOW_DOWNLOADS is global; Windows Terminal stripper lacks escaped-quote tests.
- Not yet tried in the real window: Export download, FlashWindowEx, Web Audio.

## From Plan 9b (snippets)
- The prompt screen check uses known Claude Code wording; confirm against real permission, AskUserQuestion and folder-trust prompts (acceptance row).
- The hub doesn't hold snippet writes itself, so a prompt drawn in the last moment before the click can still slip through; the client checks twice (click and before Enter).
- A ">" cursor next to a numbered list can block a snippet by mistake (refuses only, never answers).
- "Sent" shows even if the delayed Enter write fails; the blocked tooltip refreshes only when the list opens.
- No component tests for the Snippets button or editor (pure helpers only).

## From Plan 10 (Codemander)
- Installer only logs `--integration` exit codes (with /LOG); a failed call isn't shown.
- `/MERGETASKS` on the command line turns off an integration that's on but not listed.
- Update download: no GitHub host allow-list, urllib follows redirects to http; old installers pile up in %TEMP%\Codemander-Update; the installer starts before the close dialog (cancelling leaves both running); version vs filename not cross-checked.
- Launch stub and API/CLI swallow errors silently.
- A ~30 ms console flash from pywinpty when the first session starts (pre-existing).
- No DOM tests for the missing-Claude screen, Windows integration section, update note.
- WebView2 SDK DLLs may need their own Microsoft license entry in THIRD-PARTY-NOTICES before release.
- build.ps1 can fail on the network share at dist\Codemander\_internal\assets\icons; a retry fixes it (build from a local disk for releases).
- Python docstrings still say Mainframe (internal only).
