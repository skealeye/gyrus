# Mainframe — design brief

*App name: **Mainframe** (placeholder — final name TBD).*

## What it is
A Windows desktop app that runs several Claude Code sessions (AI coding agents in a terminal) inside one window. Today the user juggles 4–5 separate CMD windows. They can't tell which session is waiting on them, and when they switch back they forget what they asked and where they left off.

Each session is a **real Claude Code terminal** running inside the app. The app also reads each session's log files, so it can show a cleaner conversation view and live stats. None of this costs any extra AI tokens.

## Who it's for
One developer running 4–5 sessions at once across different projects, on one large monitor.

## What it must feel like
- **Snappy.** It's a tool you glance at dozens of times an hour. Every session's status should read at a glance.
- **Customizable.** Themes, fonts, colors and styles. See "Customization" below.
- **Calm until it needs you.** Motion and strong color are saved for "your turn" and "needs permission".

## Screens and components

### Top bar (global)
- App name.
- Subscription usage meters:
  - **5-hour limit** and **weekly limit**, each with % used and its reset time.
  - The numbers can be a few minutes stale, so show "as of" on hover.
- Remote-session count ("🛰 2 remote").
- View switcher (Tiles / List).
- Search.
- "+ New session".

### Tile view (main view)
Every tile is one live Claude Code session for one project. The mockup shows this view.

- **Header:**
  - Drag grip, project color, project name and status pill.
  - Buttons: remote (satellite) toggle, S/M/L size, pop out (⧉), full screen (⛶).
  - The header buttons sit on dark chips, so they stay readable on any project color.
- **Frame:** each tile is framed in its project color, with a tinted background and border. The chat panel and the controls/input panel sit inside the frame as separate dark rounded panels.
- **Status:**

  | State | Color | Treatment |
  |---|---|---|
  | Working | Blue | — |
  | Your turn | Yellow | Glow or pulse |
  | Needs permission | Red | Glow or pulse |
  | Idle | Grey | Shows how long it's been idle |

- **Sizes:**
  - **S, status strip:** header plus one line. The line is Claude's latest message, or "Last: …" when idle. When a permission is pending it shows the question with inline Yes/No buttons. No input.
  - **M, conversation:** only the user's questions and Claude's text replies, in readable prose. Tool calls collapse into a dim "· 3 tool calls hidden" line. Has an input.
  - **L, full terminal:** everything, including tool calls and their output, plus the controls row, stats and input.
- **Controls row (just above the input):**
  - Dropdowns: model (Opus / Sonnet / Haiku), thinking level (low / medium / high / max), verbosity (on / off).
  - Token and limit stats for the session, right-aligned.
- **Input row:**
  - A padded text field on its own background.
  - Green **Send** button. Enter also sends; Shift+Enter adds a new line.
  - **Cancel** button, which stops Claude like Esc does.
- **Satellite:** turns remote access on or off **per project**. Green means on, grey means off.
- **Right-click the header:** Rename…, project color swatches, Open folder, Close session.
- **Moving and resizing:** drag tiles to rearrange them, and resize them from the corner.

### Pop-out view (⧉)
- A large centered window with one session's full terminal.
- The rest of the app blurs behind it.
- Clicking the background or pressing Esc closes it.

### Full-screen view (⛶)
- One session fills the app as a plain terminal, with no tile frame and no other projects visible.
- A slim top bar shows the name, status, model/thinking/verbosity and "Exit full screen (Esc)".
- The input sits at the bottom.

### List view (not mocked yet; please design it)
- A Claude Desktop-style layout.
- Sessions are listed down the left, each with its color and status dot.
- The selected session fills the right side, with the same controls row and input as a tile.

### Question history (per session)
- A side panel listing everything the user has asked in that session, each with Claude's answer summarized underneath.
- Clicking an entry jumps to that point in the session.
- It fixes the "what did I ask to get that answer?" problem.

### Agents view
Claude often starts helper agents (subagents) inside a session.
- **Per tile:** a small, expandable tree of that session's agents. Each shows its task, running or finished, how long it has run, and its tokens. Clicking one shows what it read, ran and returned.
- **Background tasks:** long-running commands such as test runs or dev servers, listed with their status.
- **All-sessions panel:** every agent running across all projects in one place.
- **Agent library:** the custom agents available to use.

### Navigation and quality-of-life
- **Search across all sessions' history.**
- **Quick switcher:** Ctrl+K, type part of a project name, and jump to it.
- **Keyboard shortcuts:**
  - Ctrl+1–9 jump to a tile.
  - One key jumps to the next session waiting on you.
- **Prompt snippets:** saved prompts sent with one click, such as "run the tests and fix failures".
- **Restore on launch:** reopens the previous sessions and layout.
- **Tray icon:** shows a badge with the number of sessions waiting on you.
- **Windows Explorer:** right-click a folder → "Open in Mainframe". It isn't a screen to design, but it's how many sessions start.

### Customization (settings panel)
- **Themes:**
  - Dark (default), light, and several presets.
  - Any theme can be edited and saved under a new name.
- **Fonts:** separate choices for the interface and the terminal, each with its own size. Ctrl+scroll zooms the terminal in one tile.
- **Colors:** project color per tile, a global accent color, and a terminal color scheme (importable from Windows Terminal).
- **Styles:**
  - Tile frame: thick color frame, thin border, or none.
  - Corners: rounded or square.
  - Density: compact or roomy.
  - "Your turn" alert: pulse, steady glow, or color only, with an optional sound.

### Theme set (reuse from the user's Comfy app)
These are the user's existing themes. Mainframe should ship with the same ten. Hex values, no `#`:

| Theme | page | well | card | hover | border | text | bright | muted | accent | ok | warn | err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Comfy Dark (default) | 1a1b1e | 141517 | 25262b | 2c2e33 | 373a40 | c1c2c5 | e9ecef | 909296 | 228be6 | 69db7c | ffc078 | ff8787 |
| GitHub Light | f6f8fa | eaeef2 | ffffff | f3f4f6 | d0d7de | 24292f | 1f2328 | 57606a | 0969da | 197c36 | 916100 | cf222e |
| GitHub Dark | 0d1117 | 010409 | 161b22 | 1f2630 | 30363d | c9d1d9 | f0f6fc | 8b949e | 2f81f7 | 3fb950 | d29922 | f85149 |
| One Dark | 282c34 | 21252b | 2c313a | 333842 | 3e4451 | abb2bf | d7dae0 | 9399a5 | 61afef | 98c379 | e5c07b | e37a83 |
| Dracula | 282a36 | 21222c | 303341 | 3a3d4e | 44475a | e2e2dc | f8f8f2 | a3a7c0 | bd93f9 | 50fa7b | ffb86c | ff6d6d |
| Tokyo Night | 1a1b26 | 16161e | 1f2335 | 292e42 | 3b4261 | a9b1d6 | c0caf5 | 838aad | 7aa2f7 | 9ece6a | e0af68 | f7768e |
| Nord | 2e3440 | 272c36 | 3b4252 | 434c5e | 4c566a | d8dee9 | eceff4 | a7afbc | 88c0d0 | a3be8c | ebcb8b | d8a1a6 |
| Catppuccin Mocha | 1e1e2e | 181825 | 313244 | 3a3b52 | 45475a | bac2de | cdd6f4 | a6adc8 | cba6f7 | a6e3a1 | fab387 | f38ba8 |
| Gruvbox Dark | 282828 | 1d2021 | 32302f | 3c3836 | 504945 | ebdbb2 | fbf1c7 | bdae93 | fabd2f | b8bb26 | fe8019 | fb6957 |
| Solarized Light | fdf6e3 | eee8d5 | fffcf4 | f5efdc | d9d2bd | 4f636a | 073642 | 556266 | 268bd2 | 606f00 | 846300 | c22c29 |

Token meanings:
- **page:** app background
- **well:** recessed areas: terminal, inputs, nav
- **card:** panels
- **bright:** headings and strong text
- **ok / warn / err:** also drive the Working, Your turn and Needs permission states

**Theme picker:**
- A popover with a 2×5 grid of theme tiles.
- Hovering a tile previews it live, clicking keeps it, and Esc cancels.
- It opens from a chip in the top bar and from Settings › Appearance.

**Shared style traits from Comfy:**
- **Corner radius:** 8px default, 6px small items, 12px popovers.
- **Type scale (pt):** caption 8, body 9, subhead 10.5, title 12, page 15. Section labels are caption size, weight 600, uppercase, letter-spaced.
- **Motion:** 120/180/240 ms, cubic-bezier(.2,.7,.2,1).
- **Selection:** accent-tinted fill with an accent border.

## Please explore
1. A polished visual direction for the tile view in Comfy Dark, then the same screen in 2–3 of the other themes (one light) to prove the theming holds up.
2. The list view.
3. "Your turn" and "needs permission" treatments that are clear but unobtrusive.
4. The settings / customization panel.
5. The agents view: the tree on a tile and the all-sessions panel.
6. Question history and the Ctrl+K quick switcher.
7. An empty state: no sessions yet, with "+ New session" and recent projects.

## Out of scope for now
Predefined layout presets. They'll come after this design pass.

## Constraints
- **Toolkit:** it will be built with Python and Qt (PySide6).
  - Favor flat surfaces, borders, rounded corners and simple animations (pulse, fade).
  - A blurred backdrop behind the pop-out is fine. Avoid glassmorphism everywhere else and avoid web-only effects.
- **Density:** chat must stay readable down to M size. Terminal output is monospace.
- **Platform:** Windows 11. It should feel at home next to Windows Terminal and VS Code.
