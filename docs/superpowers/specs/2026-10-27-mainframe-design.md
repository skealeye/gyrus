# Mainframe — design

*Date: 2026-10-27. "Mainframe" is a placeholder name (see Open items).*
*Visual references live in `docs/design/`:*
- *`mainframe-mockup.html`: a clickable wireframe of the tile view.*
- *`mainframe-design-brief.md`: the brief sent to Claude Design.*
- *`claude-design/`: the Claude Design output. `claude-design-summary.md` summarizes it.*
- *`logo/`: the app emblem.*

Decisions are marked **(user)** when the user made them and **(builder's call)** when I made them as the designer; the plan may revisit the latter.

## 1. Why this exists

The user runs 4–5 Claude Code sessions at once, each in its own CMD window, and two things keep going wrong:

1. **They can't tell which window is waiting for them.** That could be a question, a permission prompt, or a finished turn.
2. **When they switch back, they've lost their place.** They've forgotten what they last asked and which question produced which answer.

Mainframe is one desktop app that runs all those sessions inside itself. It shows at a glance which ones need attention. Each session's conversation stays easy to re-read.

**Success looks like:** the user stops opening CMD windows for Claude. With one look at Mainframe they know which session wants them, and with one click they're back in context.

## 2. Goals, non-goals, anti-goals

**Goals**
- Run several real, interactive Claude Code sessions inside one window.
- Make "needs your input" impossible to miss inside the app.
- Make "where did I leave off / what did I ask" instant.
- Expose common session settings (model, thinking level, verbosity, remote access) as one-click controls.
- Show subscription usage: the 5-hour and weekly limits with reset times, plus per-session usage.
- Feel snappy, with smooth animation, and be deeply customizable (themes, fonts, colors, styles).

**Non-goals (for now)**
- macOS or Linux. Mainframe is Windows 11 only **(user)**.
- Replacing Claude Code's own interface. Mainframe hosts the real CLI, it doesn't reimplement it.
- Windows toast notifications. Alerts live on the tiles **(user)**. The exceptions, all adopted from the design export **(user)**, are:
  - the tray badge
  - an optional one-time sound
  - flashing the taskbar button, only when Mainframe isn't focused
- Predefined layout presets. They come after the design pass **(user)**. Saving your own layout is in scope.
- Multi-user or team features, and API-key billing views. The user is on a Pro/Max subscription **(user)**.

**Anti-goals: any of these would make it a failure even if it works**
- **Mainframe silently spends tokens.** Everything it shows must come from local files, hooks and the status line. Anything that would call Claude (such as AI-written summaries) must be an explicit, opt-in button.
- **Mainframe makes typing worse than a plain terminal.** That includes input lag, broken keys, mangled colors and lost scrollback.
- **Mainframe breaks the user's other tools.** OldApp already registers a status line and hooks in `~/.claude/settings.json`. Mainframe must coexist with it and with any other existing entries, and must remove itself cleanly.
- **It feels sluggish or visually noisy when nothing needs attention.**

## 3. Constraints

- **Stack (user):** a Python backend plus a React frontend.
  - **Terminal rendering:** xterm.js.
  - **Window:** a native window hosting Edge WebView2. pywebview is the expected host **(builder's call)**.
  - **Pseudo-terminals:** Python owns them through ConPTY, via `pywinpty` **(builder's call)**.
- **Reuse OldApp (`D:\Git\OldApp`)** where possible **(builder's call)**. These modules are self-contained and stdlib-only or Qt-free:
  - `app/bridge/bridge.py`: the status-line and hook bridge.
  - `app/bridge/installer.py`: merges entries into settings.json and removes them on uninstall.
  - `app/collector/spool.py`, `tailer.py`, `transcript.py`, `events.py`: the transcript tailer and parser.
  - `pricing.py`.

  Its documented gotchas apply:
  - Never call `Path.resolve()` on D:, because it turns the path into UNC.
  - Bridges must always exit 0.
  - Locked files on Windows need a retry.
  - Usage-limit data is only as fresh as the last status-line render.
- **Python 3.14** is the user's standard **(builder's call, matches their other apps)**. Packaging follows OldApp's approach (Nuitka + Inno Setup) unless the plan finds that pywebview needs something else.
- **Themes:** reuse Comfy's ten themes and its token model (`D:\Git\Comfy\scripts\theme.py`). The values are copied in `docs/design/mainframe-design-brief.md`.
- **Versioning:** the app has a version number, and it goes up with every update **(user's standing rule)**.

## 4. How it works (architecture)

```
┌──────────── Mainframe window (WebView2) ────────────┐
│ React UI: tiles · list · pop-out · full screen      │
│ xterm.js per session  ◄── pty output (websocket) ── │
│                       ── keystrokes / commands ──►  │
└─────────────────────────────────────────────────────┘
          ▲ state events / stats            │
          │                                 ▼
┌──────────── Python backend ─────────────────────────┐
│ Session manager: spawns `claude` in ConPTY per tile │
│ Hook + status-line bridge → spool → state machine   │
│ Transcript tailer → Q&A history, stats, agents      │
│ SQLite: sessions, layout, settings, history index   │
└─────────────────────────────────────────────────────┘
```

**Data sources.** The first three are free and local:
- **pty stream:** the live terminal, shown in L size, pop-out and full screen.
- **Hooks** (SessionStart, UserPromptSubmit, Stop, Notification, SessionEnd and the subagent events): drive the status of each tile.
- **Status line JSON:** supplies the 5-hour and weekly limit percentages and reset times.
- **Transcripts** (`~/.claude/projects/**/*.jsonl`): supply the M view, question history, token stats, the agent tree and search.

Mainframe's hooks must print nothing to stdout, so they never add text to Claude's context.

**Process lifetime (user).**
- **Closing the window hides Mainframe to the tray, and sessions keep running.** The Python backend therefore owns the ConPTY processes and outlives the window.
- **Quitting is done from the tray menu.** If any session is Working, Mainframe warns before ending it.
- **On the next launch,** restore-on-launch resumes the sessions.

**Coexisting with OldApp and global settings (builder's call).**
- Mainframe **never edits `~/.claude/settings.json`**.
- **What it injects:** every session Mainframe launches gets `--settings <per-session file>`, which adds:
  - Mainframe's hooks
  - a status-line wrapper that forwards the JSON to the user's existing `statusLine` command (today OldApp's) and prints that command's output unchanged
- **The result:** OldApp keeps working and keeps seeing these sessions, and Mainframe has nothing to uninstall from settings.
- **Verify in the spike:** that hooks from `--settings` run alongside the user's global hooks rather than replacing them **[unconfirmed]**. If they don't, fall back to reading OldApp's spool.
- **Sessions in outside CMD windows** send Mainframe no hooks. Mainframe detects them through recent activity in their transcript files, which is enough to offer "Bring into Mainframe".

**Internal identifier (builder's call).** The app's id and display name live in one constant. That id drives:
- the `%APPDATA%` folder
- the Explorer menu text
- the installer name
- the per-session settings files

The final name must be chosen before the first installer build. Renaming after that needs a migration.

**Tying a tile to its session.** Mainframe launches `claude` itself, so it knows the process. The hook payload's process-ancestry (the OldApp approach) or `session_id` links incoming events and transcripts back to the right tile. **(builder's call; verify in the plan.)**

## 4a. Claude Code facts this design relies on

Checked against code.claude.com on 2026-10-27. **[unconfirmed]** marks what the docs didn't settle.

**Driving a session.** The only documented way to drive an interactive session with its normal terminal interface is to write keystrokes to its pty. The SDK and `-p --input-format stream-json` modes don't render the terminal interface. So every control below types into the pty.

**Control mappings:**

| Control | Mid-session | At launch |
|---|---|---|
| Model | `/model <alias>` (Alt+P switches without clearing a draft) | `--model` |
| Effort (UI label "Thinking") | `/effort <low\|medium\|high\|xhigh\|max>` | `--effort` |
| Remote (satellite) | `/remote-control` (alias `/rc`). Run it again to disconnect. Needs a claude.ai login | `--remote-control [name]` / `--rc` |
| Verbosity (user: show/hide tool details) | Ctrl+O toggles Claude Code's detailed transcript view | — |
| Cancel | Esc (Ctrl+C also interrupts) | — |

**Rules for typing commands.** Only inject slash commands when the session is idle and its prompt is empty. While Claude is working, queue the change and show it as pending on the control **(builder's call)**.

**Hooks**
- Common fields include `session_id`, `transcript_path`, `cwd`, `effort` and `hook_event_name`.
- Notification `notification_type` values include `permission_prompt`, `idle_prompt` and `agent_needs_input`.
- Subagent hooks add `agent_id` and `agent_type`. Stop and SubagentStop include `last_assistant_message`, which is handy for the S-tile line.
- Plain stdout is injected into context only for SessionStart, UserPromptSubmit, UserPromptExpansion and PostModelSwitch. Mainframe's hooks print nothing anyway.

**Status line**
- Provides `rate_limits.five_hour` and `rate_limits.seven_day` (`used_percentage`, and `resets_at` in Unix seconds), plus `model`, `effort.level` and `context_window`.
- `rate_limits` appears only for Pro/Max, and only after the first API response.

**Transcripts**
- Main file: `~/.claude/projects/<cwd with non-alphanumerics → ->/<session-id>.jsonl`.
- Subagents: `<project>/<session-id>/subagents/`.
- The docs call the format internal and subject to change. The parser must therefore be defensive and version-tolerant: unknown lines are skipped, never fatal.

**Resume**
- `--resume <id|name|path>`.
- Two processes on one session interleave into one transcript and there is no lock. The "bring into Mainframe" flow must therefore confirm that the outside window has closed, or use `--fork-session`.

**Built-in agent view.** `claude agents` (a research preview) lists background sessions by state, and `claude agents --json --all` is scriptable. It could feed Mainframe's agents panel. It's also prior art to compare against (see Open items).

## 5. Decisions the user made

**Sessions run as real terminals.** Each tile hosts the real Claude Code CLI. The M view is a cleaner conversation view built from the same session's transcript.

**Several sessions per project.**
- A project folder can have several sessions open at once **(user)**. Each session gets its own tile and name (e.g. "OldApp · tests"), and they share the project's color.
- **The data model is project → sessions.**
  - Project level: color and the remote default.
  - Session level: name, layout slot, size, and live remote state.
- **Opening an already-open folder:** "Open in Mainframe" on such a folder asks whether to focus the existing session or start a new one.
- **Ctrl+K** matches both project and session names.

**Ways a session gets in**
1. **Windows Explorer:** right-click a folder → "Open in Mainframe". If Mainframe is closed it starts, and a new session opens in that folder.
2. **Inside Mainframe:** "+ New session" opens a folder picker with recent projects.
3. **Adopt an outside session:** Mainframe detects Claude sessions running in other windows. "Bring into Mainframe" reopens that conversation inside Mainframe with `claude --resume <id>`, and the user closes the old window. A running process can't be moved between windows, so the history moves instead.

**Tile view** (see the mockup; the visuals will be refined by the Claude Design pass)
- **Frame:** each tile is framed in its project color, with a tinted background and border. The chat panel and the controls/input panel sit inside as separate dark rounded panels.
- **Header:**
  - Drag grip, project color, name and status pill.
  - Buttons: satellite (remote), S/M/L, pop out ⧉, full screen ⛶.
  - The buttons sit on dark chips that match the controls-row grey.
- **Right-click the header:** Rename…, project color swatches, Open folder, Close session.
- **Status:**
  - Working (blue).
  - Your turn (yellow, pulsing).
  - Needs permission (red, pulsing).
  - Idle (grey, plus how long it's been idle).
- **Sizes:**
  - **S, status strip:** header plus one line. The line is Claude's last message, "Last: …" when idle, or the permission prompt with inline Yes/No. No input.
  - **M, conversation:** only the user's prompts and Claude's text replies. Tool calls collapse into "· N tool calls hidden". Has an input.
  - **L, full terminal:** everything, plus the controls row, stats and input.
- **Controls row (above the input):**
  - Model, thinking-level and verbosity dropdowns. "Thinking" maps to Claude Code's effort levels: low, medium, high, xhigh, max.
  - Session token and limit stats, right-aligned.
- **Input row:**
  - A padded text field on its own background.
  - Green **Send**. Enter sends; Shift+Enter adds a new line.
  - **Cancel**, which interrupts like Esc.
- **Satellite** turns remote access on or off for a project, not globally **(user)**. With several sessions per project, it works as follows **(builder's call)**:
  - The satellite is a live toggle on each tile. It sends `/remote-control` to that session.
  - The project remembers the last state as its default. New and restored sessions in that project launch with `--rc` when the default is on.
  - The top-bar count counts sessions.
- **Moving and resizing:** drag to rearrange, resize from the corner, and S/M/L snap to presets.

**Pop-out view:** a large centered window with the full terminal. The background blurs, and clicking it or pressing Esc closes the pop-out.

**Full-screen view:** one session fills the app as a plain terminal and no other projects are visible. A slim top bar shows the name, status, controls and "Exit full screen (Esc)".

**List view:** a Claude Desktop-style layout. Sessions are listed on the left; the selected one fills the right with the same controls and input.

**Top bar:**
- App name.
- 5-hour and weekly limit meters, with reset times and "as of" on hover.
- Remote count.
- View switcher.
- Search.
- "+ New session".

**Alerts** live mainly in the app: the tile glows or pulses. The tray badge, an optional sound and a taskbar flash (only when the app is unfocused) are covered in 5b.

## 5b. Design export: authority and additions

**Authority (user).** The Claude Design export (`docs/design/claude-design/`; previews are in `preview/`, and the summary is in `claude-design-summary.md`) is the authority on **look**, and every addition it makes is **in scope**. This spec is the authority on **behavior**. Claude Design didn't cover the pop-out, full screen or the right-click menu, so our wireframe stays the reference for those.

**Adopted additions:**
- **Permission card:** on M/L tiles, a 3-option card: Yes / Yes, don't ask again / No and tell Claude what to do. Keys 1/2/3 answer it.
- **Your turn stays lit until the user replies, clicks into the tile, or dismisses it.**
  - The pulse stops after 2 minutes.
  - The optional sound plays once.
  - The taskbar flashes only when Mainframe isn't focused.
  - The tray badge turns red if any session needs permission.
- **Agents:** queued and paused (waiting on permission) states, a Read / Ran / Returned detail pane, Stop on background tasks, a Finished tab, and "+ New agent".
- **Shortcuts:** Ctrl+J next waiting session, Ctrl+H history, Ctrl+N new session, Ctrl+Shift+F search all, Ctrl+K switcher, Ctrl+1–9 tiles.
- **Title bar:** a custom frameless title bar with a "N waiting" pill and a theme chip.
- **List view:** the sidebar is grouped by status, snippets sit at the bottom, and there are Conversation/Terminal tabs.

**Calls I made where the export and the spec disagreed (builder's call):**
- **Working uses the accent color** (blue by default), as in the export. Green stays for Send, Yes and remote-on.
- **The controls row sits above the input in both tiles and the list view.** This follows the user's own markup; the export's list view had it the other way round.
- **Terminal font:**
  - The default is **Cascadia Code**. It's the Windows Terminal font and keeps Mainframe feeling native.
  - JetBrains Mono is an option.
  - Both are bundled with the app and never loaded from Google Fonts. The UI font is Segoe UI Variable.
- **The tile stat line keeps "share of the 5-hour window"** (spec), next to tokens and context %.
- **Title bar must not wrap.** At about 1600 px, the export's labels wrap onto two lines, so the bar must collapse labels into icons before that happens.

**Permission choices (builder's call).**
- **Showing the command:** a PreToolUse hook provides the tool name and input, so the card can show "Run `npm run migrate -- --env staging`?" without reading the terminal screen.
- **Answering:** the choice is sent as the matching key (1/2/3).
- **Fallback:** if the session's prompt doesn't look like the expected menu (checked against the pty buffer), the card falls back to "Open terminal" instead of guessing. No full screen-scraping subsystem.

## 6. Features

1. **Question history:** a per-session panel listing each prompt with Claude's answer underneath. Clicking an entry jumps to that point.
2. **Search across all sessions' history.**
3. **Quick switcher:** Ctrl+K, fuzzy-match a project, then jump to it, pop it out or open it full screen.
4. **Keyboard shortcuts:** Ctrl+1–9 jump to a tile, plus a "next session waiting on me" key.
5. **Prompt snippets:** saved prompts that can be sent with one click.
6. **Restore on launch:** the previous sessions are resumed and the previous layout is restored.
7. **Agents view:**
   - Each tile can expand a tree of its subagents: task, running or finished, how long it has run, and tokens. Clicking one shows what it did.
   - Background tasks are listed with their status.
   - An all-sessions panel lists every running agent.
   - An agent library lists the custom agents available.
8. **Usage meters:**
   - Top bar: the 5-hour and weekly limits.
   - Per tile: tokens and share of the 5-hour window.
9. **Tray icon** with a badge counting the sessions waiting on the user.
10. **Customization:**
    - **Themes:** the 10 Comfy themes, with a popover picker that previews on hover. Themes can be edited and saved as new ones, imported and exported.
    - **Fonts:** UI and terminal font families and sizes, set separately. Ctrl+scroll zooms one tile.
    - **Colors:** project color, global accent, and a terminal color scheme (importable from Windows Terminal).
    - **Styles:**
      - tile frame: thick, thin, or none
      - corners: rounded or square
      - density: compact or roomy
      - alert style: pulse, glow or color only, with an optional sound
    - **Layouts:** save your own and restore them.

**Token cost:** nothing above spends tokens. Switching the model mid-conversation makes the next message re-read the whole conversation without the cache discount, so the model dropdown shows a small hint about that **(builder's call)**.

## 7. Suggested build order (builder's call; the plan may change it)

1. **Spike:** one pywebview window running xterm.js connected to one `claude` process in ConPTY. Prove it feels as good as Windows Terminal, including typing latency, colors, resizing, Esc and scrollback. Also prove that `--settings` hooks and the status-line wrapper work alongside OldApp's global entries. **If this fails, the stack decision has to be revisited before anything else.**
2. **Status:** several tiles, the hook bridge and the state machine, giving the status pills and alerts.
3. **Sizes and views:** S/M/L, pop-out and full screen.
4. **Controls:** the dropdowns, satellite and Send/Cancel, then the usage meters.
5. **Navigation:** question history, search, Ctrl+K and shortcuts.
6. **Persistence:** restore on launch, saved layouts, and adopting outside sessions.
7. **Agents view.**
8. **Customization panel and themes.**
9. **Shell and packaging:** tray, Explorer context menu, installer.

## 8. Left to the builder

- The React state library, the component structure, and the styling approach. The CSS variables must map to Comfy theme tokens.
- The websocket or IPC protocol between Python and the UI.
- The SQLite schema.
- The exact transcript-parsing rules for the M view and history. OldApp's parser is the starting point.
- Exact keystroke sequencing and timing for the control mappings in section 4a.
- The test strategy, in line with the user's other repos (pytest for the backend).

## 9. Open items

- [x] **Final app name: Gyrus** (JY-rus; the brain's folds, a hub of many sessions), chosen 2026-10-31 for v1.0.4, after Mainframe and then Codemander. Conflict research caveats, not a legal clearance: a small tool in the same ecosystem exists (github.com/prismindanalytics/gyrus); UniqueMinds.ai has pending GYRUS Class 42 applications (#99487344, #99487341) that still need a look on TSDR; the npm name `gyrus` is taken. The package, exe, installer, data folder (`%APPDATA%\Gyrus`) and UI all use the new name; old data is migrated (`gyrus/migrate.py`).
- [x] **Claude Design pass.** Folded in (section 5b).
- [ ] **Settings design.** The export designed only the Appearance section of Settings. The other six sections still need a design pass before phase 8.
- [ ] **Prior art check.** It isn't a go/no-go gate **(builder's call)**. Before planning phase 7, try `claude agents` and the Claude Desktop Code tab. If `claude agents --json` covers the agent data, build the agents view on top of it rather than parsing transcripts. Similar tools exist (Muxara, Clave, Claude Wall, Agent War Room, wmux, Herdr), but most are macOS-only.
- [ ] **Predefined layout presets.** After the design pass.
- [ ] **Logo, used for the app icon, tray icon and title bar.** The user's pixel-art "Cobra Ninja" emblem is in `docs/design/logo/`:
  - `emblem-transparent.png` and `emblem-black-bg.png`, both 1254×1254.
  - It needs small-size variants. The tray (16–32 px) probably needs a simplified head-only version.
  - The emblem echoes Hasbro's Cobra insignia and puts Anthropic's spark on the hood. That's fine for a personal app, but revisit it with the name if the app ever goes public.
