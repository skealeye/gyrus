# Claude Design export: summary

Source: `docs/design/claude-design/` (11 `*.dc.html` boards + `canvas.json`).
Compared against `mainframe-design-brief.md` and `mainframe-mockup.html` (v12 wireframe).
Rendered previews: `docs/design/claude-design/preview/*.html` (open directly in a browser).

## How the export is built

- Canvas: 3 rows of 1600×1000 boards. Row 1 = tile view in 4 themes; row 2 = list, alerts, settings, agents; row 3 = history, switcher, empty state.
- Only `Main.dc.html` is templated. Its JS (`renderVals`) holds the full 10-theme table and derives every extra token from it. Props: `theme` (10 options), `alert` (pulse / glow / color), `corners` (rounded / square).
- `Theme*.dc.html` boards are one-line `<dc-import name="Main">` wrappers:
  - GitHub Light: default props.
  - Tokyo Night: `alert="glow"`.
  - Dracula: `alert="color" corners="square"`. It doubles as the demo of the "color only" alert and square corners.
- All other boards are static Comfy Dark with hard-coded hex. They don't re-theme.
- Template constructs: `{{t.x}}` tokens, `<sc-if>`, `<sc-for>` (the theme-picker grid), and event bindings (`onClick="{{fn}}"`). The picker's live hover preview and open/close state only work in Claude Design.

## Shared design system

**Fonts**
- UI: `'Segoe UI Variable Text', 'Segoe UI', Inter, system-ui`.
- Mono: `'JetBrains Mono', 'Cascadia Code', Consolas`.
- Weights: 600 almost everywhere, 700 for solid alert pills, 500 rare.
- Inter and JetBrains Mono load from Google Fonts. The desktop app must bundle or replace them.

**Sizes (px)**
- 11: section labels, pills, captions.
- 12: body and terminal.
- 13: inputs and S-strip line.
- 14: tile names and M-size chat prose.
- 15: app name.
- 16 / 20 / 24: page headings.
- These roughly match the brief's pt scale (9 pt ≈ 12 px, 10.5 pt ≈ 14 px).

**Section labels:** 11 px, weight 600, uppercase, letter-spacing 0.08em, `muted` color.

**Spacing**
- Gaps: 2 / 4 / 6 / 8 / 12 / 14 px. Grid gutter 12 px. Tile frame padding 6 px.
- Top bar 48 px. Tile header 30 px. Buttons 28–30 px. Size-toggle buttons 22 px. Inputs 38 px.

**Radii**
- 12 px: tile frame and popovers. Corners=square sets 2 px.
- 8 px: inner panels (terminal / chat, controls). Corners=square sets 2 px.
- 6 px: buttons and chips. 4–5 px: kbd, code, segment items.
- 10–13 px: pills. Chat bubbles: `10 10 3 10`.

**Theme tokens**
- Base (the 12 from the brief): `page, well, card, hover, border, text, bright, muted, accent, ok, warn, err`.
- Derived in `Main.dc.html` (not in the brief):
  - `light`: page luminance > 0.4.
  - `onAccent / onOk / onWarn / onErr`: `#101113` when the color's luminance > 0.22, else `#fff`.
  - `accentSoft` = accent + `2e` alpha.
  - `chip` = `well` on dark themes, `card` on light themes. This is the "dark chip" behind header buttons.
  - `shadow` = `rgba(0,0,0,.5)` dark / `rgba(20,28,40,.16)` light.
  - Status tints:
    - `s.work.soft/line` = accent + `29` / `73`.
    - `s.idle.soft` = muted + `1f`.
    - `s.ok.soft` = ok + `1f`.
    - `s.turn.soft/line/glow` = warn + `24` / `80` / `73`.
    - `s.perm.glow` = err + `73`.
  - Project colors `p.*`:
    - violet 9775fa, teal 20c997, lime 94d82d, pink f06595, cyan 3bc9db.
    - Each has `bg` = color + `1c` (`26` on light) and `line` = color + `99` (`cc` on light).
  - `r.frame` / `r.panel` = 12 / 8 px (2 / 2 when square).
- `faint` isn't used anywhere.
- An off-system link blue (`#4dabf7`, `#74c0fc` on hover) appears in global CSS and in the History "Question 3 of 8" marker.

**Status colors and treatments**
- Working: `accent` (blue by default). Tinted pill with a dot and a live timer ("Working · 2m 14s").
- Your turn: `warn`. Solid pill with dark text and a timer. Tile gets a 2 px warn ring plus a 24 px halo (`warn` + 73).
- Needs permission: `err`. Solid pill. Same ring and halo in err.
- Idle: `muted`. Grey pill showing time since last reply ("Idle · 24m").
- Alert style setting:
  - pulse: the ring/halo layer animates.
  - glow: static ring.
  - color: no ring; the frame border becomes warn/err.
- `ok` (green) is used for Send, Yes, the remote-on icon, diff "+" lines and PASS.

**Motion**
- `mfPulse`: opacity .25 → 1, 1.6 s, `cubic-bezier(.2,.7,.2,1)`, infinite alternate. Applied only to the glow layer.
- `mfBlink`: terminal caret, 1.1 s `steps(2,start)`.
- Both turn off under `prefers-reduced-motion`.
- No hover or transition timings are defined, so the brief's 120/180/240 ms are unspecified.

**Icons**
- Inline SVG, 24-unit viewBox, stroke 2, round caps. Lucide/Feather style, drawn by hand.
- Brief emojis are replaced: satellite → custom dish icon, ⧉ → external-link, ⛶ → corner brackets.
- Logo: 2×2 rounded squares, top-left one in `accent`.

**Elevation:** popover `0 18px 44px shadow`; switcher dialog `0 24px 60px rgba(0,0,0,.55)`. Scrim is `rgba(8,9,10,.62)` with no blur.

## Boards

### Main: tile view, Comfy Dark (also GitHub Light / Tokyo Night / Dracula)

**Shows:** the full app, a 3-column flex-wrap grid of 5 tiles.
- roger-bot: L, Working.
- comfy: M, Your turn.
- stockcaller: S, Needs permission, with inline Yes/No.
- tcg-labels: S, Idle, "Last: …" line.
- mainframe: M, Working.

**Title bar (custom chrome, 48 px):**
- Logo and name.
- 5-hour and weekly meters (bar, %, "resets …", "as of" tooltip). Weekly bar uses warn at 81%.
- "2 remote" chip.
- "2 waiting · Ctrl+J" warn pill.
- Search box (Ctrl+Shift+F).
- Theme chip that opens the picker.
- Tiles/List segmented control.
- New session in accent.
- Min/max/close window buttons.

**Tile:**
- Grip, project color square, name, status pill.
- Header buttons on `chip` backgrounds: remote, S/M/L segment, pop-out, full screen.
- Corner resize glyph in the project color.
- L: monospace terminal with Claude Code glyphs (`›`, `●`, `⎿`), green diff lines, blinking caret. Controls panel holds Model / Thinking / Verbose dropdowns and stats ("58.2k in · 9.4k out · context 34%"), then input + Cancel + Send.
- M: chat with right-aligned user bubbles, prose replies, a clickable "· N tool calls hidden" line, and a live "Editing tile_header.py ▌" line. The second M tile (mainframe) has no controls row, only the input.

**Theme picker popover:**
- 5×2 grid. Each theme shows a mini preview (page, card bar, 4 status dots).
- Hover to preview, click to keep, Esc to cancel.
- "Duplicate and edit this theme…" link.

**Theme boards:** the light theme switches `chip` to `card` and strengthens the project tints, so header chips are light on GitHub Light, not dark.

### ListView

- **Same title bar, slimmed:** no remote chip, no waiting pill, no theme chip.
- **Left sidebar (280 px, `well`):**
  - Sessions grouped by status: "Waiting on you · 2 (Ctrl+J)", "Working · 2", "Idle · 1".
  - Each row: color square, name, status/timer, one-line latest message.
  - Selected row uses an accent tint.
  - Snippets section at the bottom with "+" and three one-click prompts ("Send to comfy").
- **Right side:**
  - Header: name, path in mono, status pill, Conversation/Terminal tabs, History and Agents buttons, remote, pop-out, full screen.
  - A 2 px project-color line under the header.
  - Centered chat column, max width about 780 px.
  - Input sits on top, with the controls row (dropdowns, stats, Cancel, Send) under it.

### Alerts: "Your turn & needs permission"

- **Spec board.** Working and Idle stay quiet; only the two alert states get solid color, a glow and motion.
- **The four states at S size, with rules:**
  - Your turn: the timer counts how long you've kept it waiting.
  - Your turn becomes Idle only after you dismiss it.
- **Permission at M/L:**
  - An `alertdialog` card at the end of the chat: "Claude wants to run a command", the command in mono.
  - 3 options with number-key hints: 1 Yes / 2 Yes, don't ask again for `npm run migrate*` / 3 No, and tell Claude what to do instead.
  - The frame glows; the card stays still.
- **Outside the window:**
  - Tray badge in warn color, or err if any session needs permission.
  - Title-bar "2 waiting" pill jumps to the next waiting session, oldest first.
  - Sound plays once per flip to Your turn.
  - Taskbar flashes only when Mainframe isn't focused.
- **Alert style picker:**
  - Pulse (default) stops after 2 minutes and holds as a steady glow.
  - Steady glow.
  - Color only.

### Settings: Appearance

- Full-page settings with a back button, its own title bar and "Search settings".
- Left nav: Appearance, Alerts & sounds, Sessions & startup, Keyboard shortcuts, Prompt snippets, Remote access, Windows integration. Only Appearance is designed.
- **Theme card:**
  - 5×2 theme grid, plus Import… and Duplicate and edit.
  - Built-in themes are read-only.
  - Token table with all 12 swatches and hex values. Roles are labelled: accent = Working, ok = Send / remote on, warn = Your turn, err = Permission.
- **Fonts card:**
  - Interface: Segoe UI Variable, 9 pt.
  - Terminal: Cascadia Code, 10 pt.
  - Live terminal sample.
  - Ctrl+scroll zooms one tile; Ctrl+0 resets.
- **Colors card:**
  - Global accent: 6 swatches plus Custom…. The accent also colors Working, but warn/err/ok stay locked to the theme.
  - Project colors: 8 swatches. New sessions take the next unused one.
  - Terminal color scheme: "Match theme", Import from Windows Terminal…, and an 8-color strip.
- **Styles card:**
  - Tile frame: Thick frame, Thin border, or "None · color strip", with thumbnails.
  - Corners: Rounded / Square.
  - Density: Compact / Roomy.
  - Your-turn alert: Pulse / Steady glow / Color only.
  - Play-a-sound switch, "Soft chime" picker and a preview button.

### Agents

- **Title bar** gains an "Agents 4" toggle with a count badge.
- **L tile (roger-bot):** the terminal shrinks and an **agents drawer** opens below it.
  - Header: "Agents · 3 · 1 running · 1 done · 1 queued" and "Background · 2".
  - Tree (left): Explore (done · 42s · 18.2k), test-runner (running) with a nested Explore child, code-reviewer (queued).
  - Detail pane (right) for the selected agent: model · time · tokens, Read · 4 (file list), Ran · 1 (command), Returned (summary).
  - Background tasks with Stop buttons: `npm run dev` (listening on :5173), `npm test` (38 of 112).
- **All agents side panel (right):**
  - Tabs: Running · 4 / Finished · 7 / Library · 5.
  - Running agents grouped by session. stockcaller shows "1 paused" in err with an Open button: the agent is waiting on permission.
  - Background tasks · 3 across all sessions.
  - Agent library cards: name, model · scope (user or project), description, plus "+ New agent".

### History: question history

- **M tile** with a "History · Ctrl+H" toggle.
- **Chat (left)** after jumping to an entry:
  - The entry is boxed and labelled "Question 3 of 8 · 6:41 PM".
  - A floating "Back to latest" pill sits at the bottom.
- **History panel (right):**
  - "You asked · 8" header, close button, "Filter questions" input.
  - Numbered list: question, time, one-line answer summary.
  - Current entry uses an accent tint.
- **Other sessions** appear as stacked S strips to the right, which shows the layout with a large focused tile.

### Switcher: Ctrl+K

- **Background:** a simplified app with a dark scrim (no blur).
- **Dialog:** 640 px wide, centered near the top.
  - Prompt: "Jump to a session or project". Typed text "sup" with a blinking caret.
  - Sections: Open sessions (status, "Jump to tile", Ctrl+2), Recent projects (path, last used), Actions (search all history for "sup" with Ctrl+Shift+F; New session in a folder… with Ctrl+N).
  - Fuzzy-match letters in bold.
  - Footer: ↑↓ move, Enter jump/open, Ctrl+Enter open in full screen, "Waiting sessions sort first".

### EmptyState

- Title bar keeps the usage meters (8% / 34%) and New session. No search or view toggle.
- "No sessions yet" with explanatory copy that mentions Explorer's "Open in Mainframe".
- Buttons: New session (Ctrl+N) and "Restore last layout · 5 sessions".
- Recent projects list: color, name, path, last used, hover "Open", plus "Browse for a folder…".
- Shortcut hints: Ctrl+K, Ctrl+1–9, Ctrl+J.

## Changes vs brief

**Status and alerts**
- Working uses **accent**, which the user can change. The brief's token note ties Working to `ok`; the design keeps `ok` for Send, Yes and remote-on.
- "Your turn → Idle only after you dismiss it": the brief has no dismiss step.
- Pulse stops after 2 minutes and holds as a steady glow.
- Sound plays once per flip.
- Taskbar flashes only when the app is unfocused.
- The tray badge turns err when a session needs permission.

**Permission and navigation**
- Permission at M/L uses a 3-option card (Yes / don't ask again / No + instruct) with 1/2/3 keys. The brief only defined Yes/No for S size.
- New shortcuts:
  - **Ctrl+J** next waiting session (the brief said only "one key").
  - **Ctrl+Shift+F** search all.
  - **Ctrl+H** history.
  - **Ctrl+N** new session.
  - **Ctrl+Enter** open in full screen from the switcher.
  - **Ctrl+0** reset zoom.

**Title bar and window**
- Custom frameless title bar with its own min/max/close.
- New items: "N waiting" pill and the theme chip.
- The remote count is a chip with an icon, not an emoji.

**Settings**
- Only Appearance is designed. The nav adds 6 more sections not in the brief: Alerts & sounds, Sessions & startup, Shortcuts, Snippets, Remote access, Windows integration.
- Theme management adds **Import…**. Built-in themes are read-only.
- Global accent excludes status colors.
- Tile-frame option "None" becomes "None · color strip".
- 8 project-color swatches. The wireframe has 6, with different hues.

**Agents**
- Adds a **queued** state, a **paused / waiting on permission** state, a detail pane (Read / Ran / Returned), Stop on background tasks, a Finished tab, library scope (user vs project), and "+ New agent".

**List view**
- Sidebar grouped by status, with snippets at the bottom.
- Conversation/Terminal tabs.
- History/Agents buttons in the session header.
- Input sits **above** the controls row, unlike tiles.

**History**
- Adds a filter box, "Question N of M" markers, and "Back to latest".

**Empty state**
- Adds "Restore last layout · N sessions" and "Browse for a folder…".

**Stats and labels**
- Stats are "in / out tokens · context %". The wireframe's "% of 5-hr" is gone.
- Model labels are plain (Opus / Sonnet). The wireframe used "Opus 5.5".

**Not designed**
- Pop-out view, full-screen view, the right-click header menu, and drag/resize feedback. Only the grip and corner glyph are shown.
- Hover, focus and pressed states, and transition durations.
- The other 6 theme variants.

**Fonts and the toolkit**
- Boards use JetBrains Mono but Settings defaults to Cascadia Code.
- Web fonts load from Google Fonts.
- Neither works as-is for PySide6.
