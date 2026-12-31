<!--
Source text of the Gyrus user guide. build_guide.py turns it into docs/Gyrus-User-Guide.pdf.
Markup: "# " chapter, "## " section, "- " bullet, "1. " numbered item, "| a | b |" table (first row is the header,
the second the --- separator), "> " note box, **bold**, `keys, paths and labels`, [[diagram:window]], [[diagram:tile]].
Plain text only: no real screenshots, no personal names or paths. Use generic examples such as "my-project".
-->

# Getting started

Gyrus is a Windows app that runs several Claude Code sessions side by side in one window. Each session is a **tile**: a full Claude Code terminal with its own status, controls and alerts. Gyrus tells you which session is working, which one is waiting for you, and what each one did while you were away.

## What you need

- Windows 10 or 11.
- **Claude Code** installed and signed in. Gyrus runs the same `claude` command you would run in a terminal. If it can't find Claude Code, Gyrus shows a **Claude Code is needed** screen with a link to the install guide and a **Check again** button.

## Install

1. Run the installer, `Gyrus-Setup-<version>.exe`. It installs for your Windows account only, so it doesn't need administrator rights.
2. Two options are offered, both off by default: a desktop shortcut, and **Add "Open in Gyrus" to the folder right-click menu**. You can change the second one later in Settings.
3. Start Gyrus from the Start menu. A splash with the logo shows while it loads.

Only one copy of Gyrus runs at a time. Starting it again brings the open window to the front.

## Open your first session

1. Click **+ New session** in the title bar, or press `Ctrl+N`.
2. Pick a folder:
   - **Recent** lists the folders you used last.
   - **Browse** shows the folders inside the current one. Click the path at the top to go back up, or press `Backspace` in an empty filter box.
   - Type in the filter box to narrow the list, or paste a full path and press `Enter` to go straight there.
   - **Browse with Windows…** opens the normal Windows folder picker.
3. Press **Open here** (or **Open my-project** when a folder is selected), or `Ctrl+Enter`.
4. Choose what to start:
   - **+ New conversation** starts a fresh Claude Code session in that folder.
   - **Earlier conversations in this folder** lists past conversations with your first and last question. Search them, then **Resume** one. A conversation marked **OPEN** is already in Gyrus (**Go to its tile**). One marked **RUNNING OUTSIDE** is open in another window (**Bring into Gyrus**; close the old window afterwards).

The new tile appears on the field and gets the keyboard. Type to Claude in it as you would in any terminal.

> From File Explorer: with the right-click option turned on, right-click a folder and choose **Open in Gyrus**. On Windows 11 it is under **Show more options**.

# The window at a glance

[[diagram:window]]

| # | Part | What it does |
|---|---|---|
| 1 | Sideline toggle | Shows or hides the sideline (`Ctrl+Shift+B`). While hidden, it shows an amber count of minimized sessions waiting for you. |
| 2 | Usage meters | Your 5-hour and weekly Claude usage, with the time each resets. |
| 3 | Waiting pill | How many sessions are waiting for you. Click it, or press `Ctrl+J`, to go to the next one. |
| 4 | Agents chip | How many agents are working across all sessions. Click for the list. |
| 5 | Catch up | Every session at a glance (`Ctrl+Shift+K`). |
| 6 | Layout | The current layout. Click to pick or edit one (`Ctrl+Shift+L`). |
| 7 | New session | Opens the folder picker (`Ctrl+N`). |
| 8 | Settings | The gear (`Ctrl+,`). |
| 9 | Sideline | Minimized sessions, with sleeping ones under **Asleep** at the bottom. |
| 10 | Field | The sessions you are working with, arranged by the layout. |
| 11 | Tile | One Claude Code session: header, terminal and controls bar. |

Two more things can appear in the title bar: a **remote** chip when any session has remote access on, and an **update** note when a new version of Gyrus is ready.

When the window is narrow, the sideline moves to a row across the top.

# Tiles

[[diagram:tile]]

## The header

| Part | Meaning |
|---|---|
| Color swatch and name | The project color and name. Hover the name to see the folder. |
| Status pill | `Starting…`, `Working · 1m 20s`, `Your turn · 3m`, `Needs permission`, `Idle · 12m` or `Session ended`. |
| Agents chip | Agents working in this session (shown only while there are some). |
| Camera / Record | Screenshot or screen recording straight into this session. |
| Dish | Remote access for this session (green when on). |
| `>_` / speech bubble | Terminal view or Conversation view. |
| Pin | Keeps the session on the field when others swap in. |
| ▾ Minimize | Sends the session to the sideline. |
| ☾ Sleep | Closes Claude but keeps the tab under **Asleep** in the sideline; click it to resume. Asks first if the session is busy. |
| ⧉ Pop out | Shows the tile large, over a dimmed field. |
| ⛶ Full screen | The tile fills the whole window. |
| ✕ Dismiss | Shown on **Your turn**: clears the alert without answering. |
| ⋯ More | Buttons that don't fit in a narrow header, plus **Auto-resume** (and **Sleep** when its button doesn't fit). |
| ✕ Close session | At the far right, set apart. Ends Claude in this tile. |

When a tile is narrow, its buttons move into the ⋯ menu one by one, so the header never wraps. Close always stays.

## The right-click menu

Right-click a tile's header for:

- **Rename…**: type a name (up to 40 characters), `Enter` to save, `Esc` to cancel.
- **Project color**: eight colors to choose from.
- **Open folder**: opens the session's folder in File Explorer.
- **Close session**.

Names and colors belong to the folder, so later sessions in the same folder get them too. A new tile is named after its folder. A second session in the same folder becomes "my-project · 2".

## Terminal and Conversation views

- **Terminal** (`>_`) is Claude Code itself. It is the default.
- **Conversation** (speech bubble) shows the same session as a readable chat: your questions and Claude's answers. Type in the **Message Claude…** box and press `Enter`. When Claude asks for permission, buttons answer it: **1 Yes**, **2 Yes, don't ask again**, **3 No, tell Claude** (or press `1`, `2`, `3`). `Esc` stops Claude.

When Claude Code opens one of its own dialogs, the tile switches back to Terminal so you can answer it there.

## Typing in the terminal

- `Ctrl+C` copies when text is selected. With nothing selected, it goes to Claude as usual (interrupt).
- `Ctrl+V` or `Ctrl+Shift+V` pastes.
- `Ctrl+Enter` starts a new line in your prompt instead of sending it.
- `Ctrl` + mouse wheel zooms the text of this tile only. `Ctrl+0` resets it.
- Claude Code's own `/voice` dictation works inside tiles.

Every key that isn't one of Gyrus's shortcuts goes to Claude, including `Ctrl+B` and `Ctrl+L`.

## Pop out and full screen

- **Pop out** lifts the tile above the field, larger. Click the dimmed background, the tile's ✕, or press `Shift+Esc` to put it back.
- **Full screen** fills the window and hides the title bar. The tile's header then carries the controls bar, a **N waiting** pill (click it to return to the grid and jump to the next waiting session) and **Exit full screen** (`Shift+Esc`).

While a tile is popped out or full screen, drag and drop on the field is paused.

## Closing and restarting a session

- ✕ **Close session** ends Claude in that tile. If Claude is working or waiting for a permission answer, Gyrus asks first: **Stop & close** or **Cancel**.
- When Claude exits by itself, the tile shows **Session ended** with **Restart** (continues the same conversation in the same tile) and **Close tile**.
- A session that can't be reopened shows **Can't reopen this session** with the reason (for example, the folder is gone) and **Remove tile** or **Pick another folder**.

# The sideline and sleeping sessions

The sideline holds every session that isn't on the field. A session is always in exactly one of the two places.

## Minimized sessions

Each session in the sideline is a small tab with its project color, its name and a status dot:

| Dot | Meaning |
|---|---|
| Amber | Your turn: Claude has finished and is waiting for you. |
| Red | Claude needs a permission answer. |
| Green glow | Claude is working, or its agents are still running. |
| Gray | Idle or starting. |

- **Click** a tab to bring the session onto the field.
- **Drag** a tab onto a slot on the field.
- **Right-click** a tab for **Open**, **Sleep**, **Auto-resume** and **Close session**.
- Hover a tab to see its status and how many agents are running.

Show or hide the sideline with the title-bar toggle or `Ctrl+Shift+B`. Gyrus remembers which you chose.

## Sleeping sessions

Every running session uses a few hundred MB of memory. Sleeping a session closes Claude (and its tools) to free that memory, but keeps its tab so you can pick it up later. Idle sessions cost no usage, so sleep saves memory, not tokens.

- **To sleep a session:** choose **Sleep** from a tile's ⋯ menu or from a sideline tab's right-click menu. If Claude is working, waiting for permission, or has agents running, Gyrus asks first ("Claude is working — sleep anyway?").
- Sleeping tabs sit under **Asleep** at the bottom of the sideline, newest first. Each shows a moon and how long it has slept (`40m`, `2h`, `3d`).
- **Click** a sleeping tab to wake it. Claude starts again with the same conversation and the session comes onto the field.
- **Right-click** a sleeping tab for **Wake**, **Wake fresh** (a new conversation in the same folder), **Auto-resume** and **Close tab**.
- Sleeping tabs stay asleep when you close and reopen Gyrus.

If a sleeping session's conversation can no longer be found, waking it says so and offers **Wake fresh**.

> Waking resumes the whole conversation, so your first message after a wake is not discounted by Claude's cache.

## Auto-sleep

A minimized session that has been idle for a while is put to sleep on its own. The default is 30 minutes. Change it, or turn it off, in **Settings › Sessions & startup › Put idle sessions to sleep after** (15 min, 30 min, 1 h, 2 h or Off).

Auto-sleep only takes sessions that are in the sideline and idle: never one that is working, waiting for you or running agents. The time counts from when the session went idle or left the field, whichever was later. A session waiting to auto-resume is never put to sleep.

## Auto-resume after a usage limit

When a session stops because your 5-hour or weekly usage limit is reached, it carries on by itself once the limit resets, picking up where it stopped. Long work keeps going while you are away.

- While it waits, the tile's status says when: **Resuming at 3:45pm**, or **Resuming Tue 9:00am** when the reset isn't today.
- Claude Code does the normal case itself. If it gives up (the PC slept through the reset, or the weekly reset is more than a day away), Gyrus types `resume` into the session at the reset instead.
- Gyrus only does that if the session is idle and its prompt is empty. If you have text in the prompt, or Claude is busy, it doesn't, and the tile says so (for example **Didn't resume: text in the prompt**).
- Typing anything into the session cancels Gyrus's resume: you are there, so it is yours to continue.
- Sleeping and closed sessions are never woken.

**Auto-resume** is on for every session. Turn it off for one session from its tile's ⋯ menu or its sideline tab's right-click menu (a sleeping tab too). The choice is kept across restarts of Gyrus, restarts of the session, and Sleep. Turned off while Claude is already waiting, Gyrus cancels the wait (with Esc, once the prompt is empty).

# Layouts and arranging

The **field** is divided into **slots** by the current layout. Each slot holds one session or is empty.

## Built-in layouts

| Layout | Shape |
|---|---|
| Auto | Fits the window: as many slots as fit comfortably (up to 3 across and 2 down). |
| Side by side | One row of slots. |
| Stacked | One column of slots. |
| Quad | 2 × 2. |
| Main + 2 | One large slot on the left, two on the right. |
| Quad + bar + side | A 2 × 2 grid, a bar under it and a tall slot on the right. |
| Priority grid | Three columns, the middle one twice as wide. |

## Choosing a layout

- Click **Layout: …** in the title bar, or press `Ctrl+Shift+L`, to open the gallery. Click a layout to use it.
- `Ctrl+Alt+1` to `Ctrl+Alt+9` switch to the layouts in gallery order: the seven built-ins first, then your own.

If the new layout has fewer slots, the sessions you used longest ago go to the sideline. The focused session and pinned sessions stay as long as possible.

## Making your own layout

1. In the gallery, click **+ New layout**, or **Edit a copy** on a built-in (your own layouts have **Edit** and **Delete**).
2. Give it a **Name** and set the number of **Columns** and **Rows** (1 to 6 each).
3. Drag across cells to make a slot. A new slot replaces any slot it overlaps. ✕ removes a slot.
4. Drag the lines between columns or rows to resize them. **Fill every cell**, **Clear** and **Even sizes** are shortcuts.
5. Click **Save and use**.

The numbers on the slots are the order in which new sessions fill them.

## Gallery options

- **Swap out: Auto** (default). Opening a session when every slot is taken minimizes the session used longest ago. Pinned sessions are never picked.
- **Swap out: Manual**. Sessions stay until you minimize them; a new session goes to the sideline instead.
- **Fill empty slots: On** (default). Sessions stretch over empty slots beside them, so no empty slot shows. While you drag a session, every slot shows again.

## Moving and resizing

- **Drag a tile by its header** onto another slot. The target says **Place here** or **Swap with my-project**. Drop on the sideline to minimize it.
- **▾ Minimize** sends a tile to the sideline. Its slot stays empty; nothing is pulled in to fill it.
- **Pin** keeps a session on the field when others swap in.
- **Drag the gaps between tiles** to resize columns and rows. Sizes are saved per layout. Double-click a gap to reset it. A focused gap also moves with the arrow keys.

A tile needs at least about 320 × 220 pixels. If the window gets too small for a slot, its session is minimized and comes back to the same slot when there is room again.

# Waiting, alerts and Catch up

## When a session needs you

A session is **waiting** when Claude has finished its turn (**Your turn**, amber) or needs a permission answer (**Needs permission**, red).

- The tile pulses in the alert color, then settles to a steady glow. How long it pulses is set in **Settings › Alerts & sounds › Pulse for** (30 seconds, 2 minutes or until answered).
- The title bar shows **N waiting** with `Ctrl+J`. Press `Ctrl+J` (or click the pill) to jump to the next waiting session. A minimized one is brought onto the field. With none waiting, Gyrus says "No sessions waiting".
- When the sideline is hidden, its toggle shows how many minimized sessions are waiting.
- Clicking into the session, or its ✕ **Dismiss** button, clears a **Your turn** alert.

## Sounds and taskbar flash

Gyrus can play a short sound and flash its taskbar button when a session starts waiting and you aren't looking at it (Gyrus is in the background, or another tile has the keyboard). Both are in **Settings › Alerts & sounds**. The taskbar flash is on by default; the sound is off.

## Catch up

Catch up shows every session at once, so you can decide where to go next. Open it with **Catch up** in the title bar or `Ctrl+Shift+K`.

- The header counts the sessions, how many need you, and how many changed since you last looked.
- Each card shows the session's status, how long ago it was active, **You:** your last question, and Claude's last answer. Sessions that need you come first, then working, then idle.
- **NEW** marks a session where something happened since you last had it focused.
- **Cards** or **List**: List shows one row per session, for scanning many.
- **Type to filter.** The filter matches session names and the text of every question and answer. If the match is in an older exchange, the card shows that exchange.
- **History (n)** (or `Space`) unfolds every question in that session. Click a question to open the session scrolled to it.
- **Open** (or `Enter`) goes to the session. **Pop out** pops it out.
- **Running outside Gyrus** lists Claude Code conversations active in other windows in the last few minutes. **Bring into Gyrus** opens one in a new tile; then close the old window, so the two don't both write to the conversation.

`Ctrl+Shift+H` opens Catch up with the focused session's history already unfolded. Arrow keys move between cards; `Esc` closes.

# Agents

Claude often runs helper agents and background commands. Gyrus shows the ones that are working right now.

- The **agents chip** (a spy icon and a number) appears on a tile's header while that session has agents working, and in the title bar for all sessions together.
- Click a chip for the list. Each row shows the task, the kind of agent (or "background command"), how long it has run, and what it is doing now, such as "Reading notes.md" or "Running npm test".
- Finished agents leave the list by themselves.
- In the title-bar list, click a row to go to that session.

The list only shows progress; it can't stop or change an agent.

# Model, Thinking, Verbose and Snippets

Under each tile's terminal is the **controls bar**.

[[diagram:controls]]

| Control | What it does |
|---|---|
| **Model** | Switches this session's model, from the same list as Claude Code's `/model` menu (older models are under **Older models**). Switching re-reads the conversation without the cache discount. |
| **Thinking** | Claude's thinking effort: Low, Medium, High, X-high or Max. |
| **Verbose** | On shows full tool output in the terminal. Changing it restarts the session with the conversation resumed ("Restarting…"). |
| **Snippets** | Saved prompts (see below). |
| **Cancel** | Stops Claude (the same as pressing `Esc` in the terminal). At a permission prompt, it answers No. |
| Stats line | Tokens in and out, how full the context is, and roughly what share of your 5-hour limit this session used. Hover for the model and the API-equivalent cost. |

Gyrus makes these changes by typing Claude Code's own commands for you. If Claude is busy, or your prompt box has text in it, the change waits and the control shows it as pending, for example "→ Opus (pending)". Hover it to see what it is waiting for. It is applied as soon as Claude finishes, or you clear the prompt.

The Verbose and remote access choices are remembered per folder, so the next session in that folder starts the same way.

## Prompt snippets

Snippets are prompts you send often, such as "run the tests and fix failures".

- Click **Snippets** and pick one. The list shows this project's snippets first, then the ones for every project. A **Sent** flash confirms it.
- **Send** snippets type the text and press Enter. **Insert** snippets type it and let you finish the prompt.
- While Claude is asking you a question or for permission, snippets are disabled ("Snippets can't answer Claude's question"), so a click can never answer for you.
- **+ New snippet** and **Edit snippets…** at the foot of the list open the editor in Settings.

In **Settings › Prompt snippets**, each snippet has a **Name**, **Text**, **When clicked** (Send or Insert) and **Show in** (every project, or one project). Drag rows, or focus one and press `Alt+Up` / `Alt+Down`, to reorder. **Delete** has an **Undo** for a few seconds.

# Links and files

## Links in the terminal

Web addresses and file or folder paths (such as `C:\work\my-project\notes.md`) in a terminal are clickable. A click opens a small menu:

| Link to | Menu |
|---|---|
| A web page | **Open** (in Chrome if installed, else your default browser), **Copy link** |
| A file | **Open** (in its usual app), **Go to folder** (Explorer, with the file selected), **Copy path** |
| A folder | **Open** (in Explorer), **Go to folder**, **Copy path** |
| Nothing there | **Not found** |

A space ends a plain-text path, so a path with spaces in it is only partly clickable.

## Dropping files

Drag files or images from File Explorer onto a tile's terminal to type their paths into the prompt, as the normal Claude Code terminal does. Paths with spaces are quoted. Nothing is sent until you press Enter. An image dragged from a web page is saved to a temporary file first, and that path is typed.

# Screenshots and recording

Each tile has a **camera** and a **record** button to show Claude something on your screen in one step.

## Screenshot

1. Click the **camera** on the tile.
2. The screen freezes and dims on every monitor. Drag a box around what you want.
3. Release the mouse. The picture's path is typed into that session's prompt, and the terminal gets the keyboard so you can add a note. Press Enter to send.

A click without dragging, `Esc`, or a right-click cancels.

## Screen recording

1. Click **record** on the tile and drag a box over the live screen. Recording starts when you release the mouse (`Esc` cancels before that).
2. A thin red outline marks the area, and a small bar beside it shows the time and **Stop**. The tile's record button pulses red.
3. Click **Stop**, or the tile's record button again. Recordings stop on their own after **2 minutes**.
4. The video's path is typed into the prompt, as with a screenshot.

Only one recording can run at a time (other tiles say "Recording in another session"). Recordings have no sound. If the session ends during a recording, the recording is thrown away.

Captures are saved in `%TEMP%\gyrus-captures` and deleted after 7 days. Gyrus stays visible during a capture, so it can appear in it. The installed app includes ffmpeg for recording, and makes it available to Claude in its sessions so Claude can read videos.

# Usage meters

The **5-hour** and **Weekly** meters in the title bar show how much of your Claude plan's usage limits you have used, and when each one resets ("resets in 2h 14m", "resets Fri 9 AM").

- A meter turns amber above 80%.
- The numbers come from Claude Code itself while your sessions run. Until a session reports, the meter shows a dash. Hover a meter to see when it was last updated; usage can lag a few minutes, and a reading older than 10 minutes is dimmed.
- After a limit resets, the meter shows **reset** until new numbers arrive.

Each tile's stats line also estimates that session's share of the 5-hour limit ("≈3% of 5h").

# Remote control

Claude Code's **Remote Control** lets you continue a session from the Claude app on your phone or the web. Gyrus gives each tile a button for it.

- Click the **dish** button on a tile's header (or **Remote access** in its ⋯ menu) to turn it on or off. It is green while on.
- The title bar shows **N remote** while any session has it on.
- If Claude is busy or your prompt has text in it, the change waits. Hover the button to see why ("Remote access: turning on, not typed yet").
- The first time, Claude Code may ask you to confirm; Gyrus tells you to answer it in the terminal.
- The choice is remembered per folder for new sessions.

You can also type `/remote-control` yourself; Gyrus notices and updates the button.

# Settings

Open Settings with the gear in the title bar or `Ctrl+,`. Use the search box to find any option. Close it with the back arrow or `Esc`. Changes apply at once.

## Appearance

| Option | Choices |
|---|---|
| Theme | Comfy Dark (default), GitHub Light, GitHub Dark, One Dark, Dracula, Tokyo Night, Nord, Catppuccin Mocha, Gruvbox Dark, Solarized Light. **Duplicate and edit** makes your own copy to rename, recolor or delete. **Import…** and **Export** read and save theme files (.json). |
| Fonts | Interface font (Segoe UI Variable, Segoe UI, System) and size (Small, Normal, Large, Larger). Terminal font (Cascadia Code, JetBrains Mono, Consolas) and size (10–24 px, default 14). A live preview shows the result. |
| Global accent | Theme accent, Violet, Cyan, Teal, Pink, Indigo, or a custom color. Alert colors stay with the theme. |
| Project colors | The colors new projects are given. Change one project's color from its tile's right-click menu. |
| Terminal color scheme | Match theme, or **Import from Windows Terminal…** to use one of its color schemes. |
| Tile frame | Thick frame, Thin border, or None · color strip. |
| Corners | Rounded or Square. |
| Density | Compact or Roomy. |
| "Your turn" alert | Pulse, Steady glow, or Color only. |
| Animations | On, Reduced (no pulsing or moving tiles), or Match Windows. |

## Alerts & sounds

| Option | Choices |
|---|---|
| "Your turn" alert | Pulse, Steady glow, or Color only (the same option as in Appearance). |
| Pulse for | 30 seconds, 2 minutes (default), or Until answered. After that the tile keeps a steady glow. |
| Play a sound | Off by default. Soft chime, Ping or Knock, with a preview button. |
| Flash the taskbar | On by default. Flashes Gyrus's taskbar button while Gyrus is in the background. |

## Sessions & startup

| Option | Choices |
|---|---|
| When closing Gyrus | Ask (default), Keep sessions for next time, or Close all sessions. |
| New sessions start in | The last used folder's parent (default), or a fixed folder you choose with **Browse…**. |
| Put idle sessions to sleep after | 15 min, 30 min (default), 1 h, 2 h, or Off. |

## Other sections

- **Keyboard shortcuts**: the list of Gyrus's shortcuts (see the table later in this guide).
- **Prompt snippets**: create, edit, reorder and delete snippets.
- **Windows integration**: **Add "Open in Gyrus" to the folder right-click menu** (installed app only).
- **Updates**: **Check for updates** once a day (on by default; nothing but the request itself is sent) and **Check now**. When a check finds a newer version, **Update to X.Y.Z** appears next to it and installs it (see Updating).

If Gyrus can't read its settings file, Settings says **Changes last until Gyrus closes**, and the file is left untouched.

# Closing, restoring and updating

## Closing Gyrus

Closing the window asks **Close Gyrus?** when you have sessions open:

- **Keep them for next time**: they reopen where you left off, in the same layout.
- **Close all sessions**: next time starts empty. You can still resume any of them from **New session**.
- **Remember my choice** stops the question. Gyrus still asks if a session is working, and lists those sessions, because closing stops them partway through (their conversations are saved; the unfinished reply is lost).

Change the choice later in **Settings › Sessions & startup › When closing Gyrus**.

## Starting again

With kept sessions, Gyrus reopens each one with its own conversation, name, color, model, thinking level, slot, pin and the layout. Tiles show **Resuming conversation…** until Claude is ready. Sleeping tabs stay asleep.

A message in the bottom-right corner says **Picked up N sessions from last time** (or "Picked up N of M…" if some couldn't be reopened). If you told Gyrus to remember your close choice, the message offers **Ask me again on close**.

Gyrus also keeps sessions running through a short network drop or a PC sleep, and reconnects to them.

## Updating

- Gyrus checks for a new version once a day. When one is ready, the title bar shows **Gyrus X.Y.Z is available** with **Update** and **Later**.
- **Update** is all you click. Gyrus downloads the installer and checks its size and checksum ("Downloading and checking…"), then closes the normal way (your keep or close choice applies, so kept sessions are picked up afterwards). Once Gyrus has closed, the new version installs silently, with no setup wizard, and Gyrus opens again by itself.
- The install keeps your choices: the desktop icon and the right-click "Open in Gyrus" stay as they are, and Gyrus stays in the same folder.
- If the download doesn't match, Gyrus says "The download didn't check out" and runs nothing.
- If you click **Cancel** in the close dialog, Gyrus stays open and nothing is installed. Click **Update** again whenever you're ready. (If Gyrus takes more than 10 minutes to finish closing, the update gives up and installs nothing.)
- **Later** hides the note until a newer version comes out.
- **Settings › Updates › Check now** checks right away: "You're up to date", "Gyrus X.Y.Z is available", or "Couldn't check for updates". When there is an update, **Update to X.Y.Z** next to it does the same as the title bar's **Update**, and the title-bar note shows up too.
- Each step of an update is written to `%APPDATA%\Gyrus\update.log` (and Setup's own log to `update-setup.log`), in case something goes wrong.

Your sessions, layouts and settings are kept in `%APPDATA%\Gyrus` and survive updates.

# Keyboard shortcuts

## Anywhere in Gyrus

| Keys | Action |
|---|---|
| `Ctrl+N` | New session |
| `Ctrl+J` | Jump to the next session waiting for you |
| `Ctrl+Shift+K` | Catch up: what each session did while you were away |
| `Ctrl+Shift+H` | Catch up history for the focused session |
| `Ctrl+Shift+B` | Show or hide the minimized sessions (sideline) |
| `Ctrl+Shift+L` | Open the layout gallery |
| `Ctrl+Alt+1` – `Ctrl+Alt+9` | Switch to layout 1–9 |
| `Ctrl+,` | Open or close Settings |
| `Shift+Esc` | Put a popped-out session back / exit full screen |

## In a terminal

| Keys | Action |
|---|---|
| `Ctrl` + mouse wheel | Zoom the text in this session |
| `Ctrl+0` | Reset this session's zoom |
| `Ctrl+Enter` | New line in the prompt |
| `Ctrl+C` | Copy the selection (with no selection it goes to Claude) |
| `Ctrl+V`, `Ctrl+Shift+V` | Paste |

Every other key goes to Claude.

## In dialogs and menus

| Where | Keys |
|---|---|
| New session | `↑` `↓` select, `Enter` open folder, `Ctrl+Enter` open here, `Backspace` (empty filter) up a folder, `Esc` close |
| Catch up | Arrow keys move, `Enter` open or bring in, `Space` show history, `Esc` close |
| Conversation view | `1` `2` `3` answer a permission prompt, `Enter` send, `Esc` stop Claude |
| Tile menus | `↑` `↓` move, `Enter` choose, `Esc` close |
| Snippets editor | `Alt+Up` / `Alt+Down` reorder |
| Settings, gallery, dialogs | `Esc` close |

# Troubleshooting

## Terminals go blank after restoring the window

In versions before 1.0.34, terminal text could vanish after the Gyrus window was minimized and restored. This is fixed in 1.0.34. Update Gyrus (Settings › Updates › Check now).

## Model or Thinking changes fail after Claude Code updates

Gyrus changes the model and thinking level by working Claude Code's own `/model` menu. When a Claude Code update changes that menu, a change can fail: a message such as "Couldn't switch model: …" or "Couldn't change thinking: …" appears, and Gyrus closes the menu without choosing anything. Until a Gyrus update catches up, make the change yourself in the terminal with `/model`, and check for a Gyrus update.

## "Couldn't check for updates"

Gyrus couldn't reach GitHub, where new versions are published. Check your internet connection (and any firewall or proxy) and try **Check now** again later. The daily background check fails silently and tries again the next day.

## A tile says "Can't reopen this session"

Its folder was moved or deleted, or its conversation can't be found. Use **Pick another folder** to start a session elsewhere, or **Remove tile**. For a woken sleeping tab, **Wake fresh** starts a new conversation in the same folder.

## Claude Code is needed

Gyrus can't find Claude Code. Install it (the screen links to the guide), make sure `claude` runs in a normal terminal, then click **Check again**.

## Recording is unavailable

- "Recording in another session": only one recording runs at a time. Stop the other one first.
- "Recording needs ffmpeg (not found)": the recorder is missing. Reinstall Gyrus.

## Snippets are grayed out

Claude is asking a question or waiting for permission. Answer it first; snippets can't answer for you.

## Where the log is

Gyrus writes a log to `%APPDATA%\Gyrus\gyrus.log` (about 1 MB, with one older file kept beside it). If something goes wrong, this file says what happened. Settings, layouts and saved sessions are in the same folder.
