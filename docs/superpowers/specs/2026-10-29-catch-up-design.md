# Catch up (Plan 6, navigation): design

**Status:** agreed with the user on 2026-10-29 through the clickable mockup `docs/design/prototypes/catch-up.html`. The mockup sets the look and motion. This document sets the behavior.

**Relation to the main spec** (`2026-10-27-mainframe-design.md` §6 items 1–5 and §7 step 5): this is the navigation plan. The question history (Ctrl+H), search across sessions (Ctrl+Shift+F) and the quick switcher (Ctrl+K) become **one screen, Catch up**. Prompt snippets move out of this plan (see §6).

## 1. Why

- The user runs several sessions. After stepping away, they **scan all of them to decide which to pick up**.
- They need **the last question they asked and Claude's last answer** for each session, and to know what changed while they were gone.
- The full history is the less common need. It should be there, but behind one click.

## 2. Goals, non-goals and anti-goals

**Goals**
- One key shows every session's state, your last question and the last answer.
- Sessions that need you are on top.
- What changed since you last looked is obvious.
- Type to filter by session name or by anything you asked or were told.
- Opening a session from the overview is one key or click.

**Non-goals**
- Searching conversations of sessions that aren't in Mainframe right now. Closed and past sessions come with the persistence plan.
- Editing or resending past prompts.
- Snippets.

**Anti-goals**
- Catch up opening by itself. The user said "only when I ask for it".
- Anything that types into or disturbs a session just because it is shown in the overview.
- An overview that is slow to open with 20 sessions.

## 3. The overview

- **Opening it:** **Ctrl+Shift+K** or a "Catch up" button in the title bar. It's a full-window overlay over a blurred background. Esc or a click on the background closes it, and so does the same shortcut again. Plain Ctrl+K is Claude's "delete to end of line", so it stays with the terminal; the mockup used Ctrl+K for the demo only.
- **One card per Mainframe session,** open or minimized. Each card has:
  - the project color bar and name
  - the status pill: Needs you (amber, pulsing), Working or Idle
  - how long since the session's last activity
  - **"You"** followed by your last question
  - **Claude's last answer**, 3 lines. It's amber with a "?" when the last thing is Claude asking you something (a question or a permission prompt).
  - where the session is: "open · slot N" or "minimized"
  - buttons: **Open**, **History (n)**, **Pop out**
- **NEW badge:** something happened in the session since you last looked at it. A session counts as "looked at" while its tile has keyboard focus, and when you open it from Catch up. Being visible but unfocused, or just selected in Catch up, doesn't count.
- **Order:** needs you first, then working, then idle. Within each group, the most recent activity comes first.
- **Header:** "N sessions · N need you · N changed since you last looked".
- **Cards / List switch:** List shows one-line rows of name, status, time and your last question, for scanning many sessions. Each row ends in a "History (n) ▾" toggle that unfolds the history under the row, and the rows below slide down. The choice is remembered.
- **Motion:** cards rise in staggered when the overview opens.

## 4. History and filter

- **History (n), or Space on the selected card,** expands the card. The card **stays in its row** and spans the full width, and the cards that shared its row slide below it (FLIP animation, about 340 ms). Its history unfolds inside the card. Only one card is expanded at a time; collapsing slides everything back.
- **The history** lists every question with the first line of its answer, oldest first, with the latest marked.
- **Clicking a question** opens that session and scrolls its terminal to that question. The terminal's search finds the question text in its scrollback. If it isn't there any more, the session opens with a toast "That part is no longer in the terminal; showing the latest" (the Conversation view still has it).
- **The filter box** has focus when the overview opens. Typing filters the cards. It matches session names and the text of every question and answer in the session. Matches are highlighted.
- **When the match is in an older exchange,** the card shows that exchange instead of the latest, marked "match from earlier in this session".
- **Keyboard:** arrow keys move the selection (by card in the grid, by row in List), Enter opens, Space expands, Esc closes.

## 5. Opening a session from Catch up

- **Open, Enter or a click:** an open session gets keyboard focus. A minimized session is promoted onto the layout first, using the same rules as clicking its chip, then gets focus. The overview closes.
- **Pop out** pops the session out. It is promoted first if it is minimized, as in Plan 5.
- **Opening a session** marks it as looked at.

## 6. What happens to the main spec's navigation items

- **Question history (Ctrl+H):** it lives in Catch up's History. **Ctrl+Shift+H** opens Catch up with the focused session's history already expanded (my call; plain Ctrl+H is backspace in a terminal).
- **Search all (Ctrl+Shift+F):** it is Catch up's filter. Ctrl+Shift+F isn't needed, because Ctrl+K already focuses the filter (my call).
- **Quick switcher (Ctrl+K in the main spec):** Catch up is the switcher, on Ctrl+Shift+K.
- **Shortcuts:**
  - **Ctrl+J** (next waiting) and **Ctrl+N** stay.
  - **Ctrl+1–9** belong to Claude and stay that way, as Plan 5 ruled.
  - **Jumping to a session by position isn't added.** Catch up plus Enter covers it (my call).
- **Prompt snippets:** moved out of this plan into the customization plan, where saved settings and the Settings panel live (my call; the user didn't mention snippets).

## 7. Data

- **Source:** each session's transcript JSONL. `mainframe/transcript.py` already reads exchanges (question, answer, tools, time) for the Conversation view.
- **Catch up needs per session:** the last exchange, the full exchange list (for History and the filter), and the time of the last activity.
- **How the data reaches the overview:**
  - The hub keeps a small per-session summary up to date: last question, last answer, last activity time and exchange count, on transcript change.
  - It sends the summaries when Catch up opens, and updates while it is open.
  - Full exchange lists for History and the filter are fetched on demand. They are cached until the transcript changes.
- **Status and "needs you"** come from the existing status machine. "Claude is asking" uses the existing permission state, or a last answer that ends in a question.
- **Looked-at times** are kept in the frontend for the run. They aren't saved; persistence can add that later.

## 8. Constraints

- **Speed:** opening Catch up with 20 sessions renders immediately from the summaries already in memory. History and filtering may load lazily, with a spinner on the card.
- **Ownership:** Catch up never sends input to a session. It doesn't change placement, except when you open a session from it.
- **Wording:** plain words only in the UI, never "field" or "sideline".
- **Reduced motion** (`html[data-motion="reduced"]`): no rise, slide or unfold animation.
- **Keyboard ownership:** while Catch up is open, keystrokes go to it, not to a terminal. Esc closes it and does not reach Claude.

## 8a. Calls made after the builder check (mine, for the user to check)

- **Last activity** is the later of the transcript's last change and the session's last status change. A card is NEW when its last activity is newer than the time you last looked at it, so a status flip on its own (for example Working → Idle when Claude finishes) also counts.
- **"Claude's last answer"** is the last text Claude wrote in the latest exchange, not the whole turn, shown up to 3 lines. It's amber with "?" when the session is waiting on a permission prompt, or the last paragraph of that text ends with "?".
- **History length:** History and the filter cover the latest 200 exchanges per session. The Conversation view's 50-exchange cap stays as it is.
- **A session with no transcript yet** shows "No questions yet" on its You line and sorts by status like any other.
- **Jumping to a question** searches the terminal for the question's first line and takes the last match. It's best effort, and the toast covers a miss.
- **Pop out from Catch up** promotes the session if it's minimized, pops it out and closes the overview.
- **Shortcuts** are app-level and work even while a terminal has focus, as Ctrl+J and Ctrl+N do.

## 9. Left to the builder

- Summary and exchange message shapes on the websocket.
- How the terminal is scrolled to a question. The xterm search addon is the likely tool.
- Component structure, and whether the List choice is saved in `layouts.json` or `localStorage`.
- Tests: pytest for the summary and transcript reading; vitest for ordering, filtering, matching an older exchange, keyboard movement and looked-at tracking.
