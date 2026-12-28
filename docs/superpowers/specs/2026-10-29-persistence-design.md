# Persistence (Plan 7): design

**Status:** agreed with the user on 2026-10-29 through the clickable mockup `docs/design/prototypes/persistence.html`. The mockup sets the look. This document sets the behavior.

**Relation to the main spec** (`2026-10-27-mainframe-design.md`): this covers §5 item 3 (adopt an outside session), §6 item 6 (restore on launch) and the quitting rules in §4 ("If any session is Working, Mainframe warns before ending it"). Saved layouts already shipped in Plan 5.

## 1. Why

- The user runs several Claude sessions at once. Today, closing Mainframe loses all of them, and the next launch starts with one fresh session.
- The user said: "if i close the app, and reopen would be nice if all the sessions are still active (on app close there should be an option to close all sessions)."
- The user still starts Claude from cmd or PowerShell at times, and wants to bring such a session into Mainframe.
- The user also wants to pick up earlier conversations in a folder, not only the ones running now.

## 2. Goals, non-goals and anti-goals

**Goals**
- Reopening Mainframe brings back every session it had, in the same layout, each on its own conversation.
- Closing asks once whether to keep the sessions for next time or close them all, with a way to stop asking.
- Closing warns before stopping sessions that are still working.
- Claude sessions running outside Mainframe can be brought in.
- Any earlier conversation in a folder can be resumed from New session.

**Non-goals**
- Keeping Claude processes alive while Mainframe is closed. Quitting ends them; "still active" means each conversation is resumed with `claude --resume <id>` next launch. Hiding to the tray while sessions keep running is the tray plan (Plan 10).
- Searching every past conversation from Catch up. Catch up stays limited to sessions in Mainframe plus the outside group.
- Moving a running process from another window. Only its conversation moves.

**Anti-goals**
- Losing a session because a save file was half-written or unreadable.
- Restoring into the wrong conversation (for example two tiles in one folder swapping conversations, or `--continue` picking someone else's).
- Bringing in an outside session without telling the user to close the old window.
- Typing anything into, or killing, a Claude process Mainframe didn't start.
- Any dialog that replays its opening animation when you click inside it. The user flagged this in the mockup ("no bouncing when clicking"): selecting an option or a row changes only the selection.

## 3. Closing Mainframe

- **When:** closing the main window quits Mainframe for now, so the dialog appears on window close. When the tray arrives (Plan 10), closing the window hides to the tray and this dialog moves to the tray's Quit.
- **With no sessions open,** Mainframe closes without asking.
- **The dialog,** "Close Mainframe?", says how many sessions are open and offers two choices:
  - **Keep them for next time** (selected by default): "They reopen where you left off, in the same layout."
  - **Close all sessions:** "Next time starts empty. You can still resume any of them from New session."
- **Remember my choice:** a checkbox. When it's on, later closes skip the dialog and use that choice, unless a session is still working. The note under it says it can be changed later in Settings. Until the Settings panel exists (customization plan), the next launch's restore message carries an **Ask me again on close** link that clears the remembered choice (when "Close all sessions" was remembered, the message reads "Started fresh, as you chose on close" with the same link).
- **Still working:** if any session is Working, an amber box lists those sessions (color, name, what Claude is doing) and says: "Closing stops them partway through. Their conversations are saved; the unfinished reply is lost." The confirm button becomes a red "Close anyway". This box shows even when the choice is remembered.
- **Cancel,** Esc, or a click outside the dialog keeps Mainframe open.
- **Closing** stops every Claude process Mainframe started, after saving what is needed to restore them.

## 4. Reopening

- **What comes back:** every session that was in Mainframe at close, if the user chose to keep them. Each one keeps:
  - its folder and its own conversation (resumed by Claude session id with `--resume <id>`, never `--continue`)
  - its name and color (already saved per project)
  - its model, thinking level and verbose setting, as the existing restart keeps them; remote control follows the project's default, as for any new session
  - where it was: its slot in the layout, minimized, or pinned
  - the active layout, the minimized panel's open state and the other layout settings (already saved by Plan 5)
- **Open tiles** show "Resuming conversation…" until Claude is ready. **Minimized sessions stay minimized** and resume too.
- **A session that never got a conversation** (started but nothing asked) comes back as a fresh session in the same folder and slot.
- **A session whose folder is gone,** or whose conversation can't be found, gets a gray tile: "Can't reopen this session" with the reason, and two buttons: **Remove tile** and **Pick another folder** (opens New session). It is not dropped silently.
- **A message** in the bottom-right says "Picked up N of M sessions from last time" (or "Picked up N sessions from last time" when all came back), with OK. It closes by itself after a few seconds.
- **With nothing to restore** (first launch, or "Close all sessions" chosen), Mainframe starts as it does today.
- **Launched with a folder** (`python -m mainframe <folder>`, later the Explorer menu): sessions are restored first. If one of them is in that folder, it gets focus; otherwise a new session opens in that folder, placed like any new session.
- **Only one Mainframe runs at a time.** A second launch hands its folder to the running copy, which applies the rule above and comes to the front, and the second launch exits. Two copies would fight over the restore file and see each other's sessions as outside.
- **Order:** Catch up, the minimized panel and Ctrl+J work as usual once sessions are back. Restored sessions are not marked NEW.

## 5. Sessions running outside Mainframe

- **Finding them:** Claude writes each conversation to a transcript under `~/.claude/projects/`. A transcript that changed in the last 15 minutes and doesn't belong to any Mainframe session counts as running outside. This works however the session was started (cmd, PowerShell, VS Code).
- **Where they show:** at the bottom of Catch up, under "Running outside Mainframe", one dashed card each, after the Mainframe sessions. The Catch up header adds "· N running outside Mainframe".
- **Each card** shows the folder's project color and name, an "in another window" pill, how long since it was last active, the folder path, your last question and Claude's last answer, and **Bring into Mainframe**.
- **Bring into Mainframe** opens a new tile in that folder with `claude --resume <id>`, placed like any new session. The card then shows: "Opened in Mainframe. Close the old cmd window, so the two don't both add to this conversation." It leaves the outside group the next time Catch up opens, and the session appears with the others.
- **The filter** in Catch up also matches outside cards (name, folder, last question and answer).
- **Mainframe never touches the outside process.** Closing the old window is the user's job, as the main spec (§5 item 3) already settled. The adopted tile resumes the same conversation id; it doesn't fork. If both keep writing, the transcript mixes, which is what the reminder is for.
- **Not outside:** conversations Mainframe ran itself never count as outside, including tiles closed with ✕, sessions stopped by "Close all sessions", and restored sessions whose Claude session id isn't known yet. Mainframe keeps a saved list of the conversation ids it has run (in the restore file, kept across restarts) and excludes them.

## 6. Resuming an earlier conversation

- **Where:** in New session (the integrated folder picker from Plan 2). After a folder is chosen, the dialog lists:
  - **+ New conversation** at the top, selected by default. The confirm button says **Start**.
  - **Earlier conversations in this folder,** newest first: the first question, "Last:" and the last question, when it was last active, and how many questions it has.
- **Tags:**
  - **OPEN:** the conversation is in a Mainframe tile already. The button says **Go to its tile**, which focuses it (promoting it if minimized) instead of opening a second copy.
  - **RUNNING OUTSIDE:** same rule as §5. The button says **Bring into Mainframe**, and the footer says "Close the old window after it opens here."
  - Otherwise the button says **Resume**, which opens a tile with `--resume <id>`.
- **Search questions:** a filter box above the list matches the text of every question in each conversation, with matches highlighted.
- **Length:** the 20 most recent conversations, then **Show more** for the next 20.
- **Closing a tile with ✕** doesn't lose the conversation: it stays in this list.
- **Empty folder:** only "+ New conversation" shows, with no "Earlier conversations" heading.

## 7. Constraints

- **Safe saving:** the restore file is written atomically (write a temp file, then replace), like the layout and project stores. An unreadable file is left in place and never overwritten by an empty one; Mainframe starts as if nothing was saved and says so in the restore message.
- **Saved early, not only on close:** the session list is saved whenever it changes (spawn, end, Claude session id learned, move), so a crash or a killed process still restores.
- **Ownership:** only Claude processes Mainframe started are ever stopped. Outside sessions are read from their transcripts only.
- **Speed:** opening New session or Catch up must not wait on reading every transcript in full. Lists show what is known at once and fill in the rest.
- **Wording:** plain words only in the UI, never "field" or "sideline". US spelling.
- **Reduced motion** (`html[data-motion="reduced"]`): no pop, fade or rise animation.
- **No bounce on click:** dialogs animate only when they open (see §2 anti-goals).

## 8. Calls I made (for the user to check)

- The dialog text, the default ("Keep them for next time") and "Remember my choice".
- 15 minutes as the "running outside" window.
- 20 conversations per page in the picker.
- Restored sessions resume in the background even when minimized, so they're ready when opened.
- Launching with a folder restores first, then focuses a restored session in that folder or opens a new one there.
- Only one Mainframe runs at a time; a second launch hands its folder over (the reviewer's point; needed later by the Explorer menu anyway).
- Mainframe's own recent conversations never show as running outside, using a saved list of conversation ids it ran.
- Restored sessions keep model, thinking level and verbose; remote control follows the project default.
- Bring into Mainframe resumes the same conversation id and relies on the reminder, as the main spec settled; it doesn't wait for the old window or fork.
- The restore message closes by itself, and carries "Ask me again on close" while a choice is remembered and Settings doesn't exist yet.

## 9. Left to the builder

- The save file's shape and location (under `%APPDATA%\Mainframe`), and how restored sessions map to their saved slots.
- How the window close is intercepted in pywebview and handed to the frontend dialog.
- How transcripts are listed per folder and which fields are read for the picker rows.
- Message shapes on the websocket.
- Tests: pytest for the save file, outside detection and the per-folder conversation list; vitest for the dialog logic, the picker's tags and filter, and restore placement.
