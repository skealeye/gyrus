# Prompt snippets (Plan 9b): design

**Status:** the user chose to skip the questions ("skip") on 2026-10-30. This design is built from the main spec, the Claude Design export and the Plan 9 inputs. Every call not in those is marked **(my call)** for the user to check.

**Sources:**
- Main spec `2026-10-27-mainframe-design.md` §6 item 5: "saved prompts that can be sent with one click".
- The export's List view sidebar `docs/design/claude-design/ListView.dc.html:96-100`. It has a "SNIPPETS" header with a "+" (Add snippet), and snippet buttons titled "Send to <session>".
- The Settings nav entry "Prompt snippets" (`Settings.dc.html:41`).
- The brief's example "run the tests and fix failures".
- Inputs: `docs/design/plan9-inputs.md` §6.

## 1. Why

- The user often types the same requests to Claude in several sessions. Snippets make those one click.

## 2. Scope

**In this plan**
- A **Snippets** button in each tile's control row.
- A **Prompt snippets** section in Settings, with an editor.
- Storage in `settings.json`.

**Not in this plan (my call)**
- **The List view sidebar:** the List view isn't built yet, so its sidebar snippets come with it.
- **Variables or templates** in snippet text.
- **A keyboard shortcut** for snippets.
- **Sending one snippet to several sessions** at once.

**Anti-goals**
- **Answering a prompt by accident:** a snippet must never answer a permission prompt or a question Claude is asking. Typed text there would pick an option.
- **Lost edits:** a snippet edit lost to a half-written file. The settings store rules from Plan 9 apply.
- **Interrupting Claude:** a click must never interrupt Claude or restart anything.

## 3. Sending a snippet (tiles)

- **The button:** each tile's control row (the dropdown row above the input, and the header controls where the row is shown) gets a **Snippets** button, which opens a list above it.
  - The list shows this project's snippets first, then the global ones (my call). Clicking one sends it to that tile's session. The list closes on send.
  - The button shows when the session is live. It is disabled with the tooltip "Snippets can't answer Claude's question" while the session waits on a permission or a question, which is the "Your turn" state that comes from a prompt (my call).
  - While Claude is Working, a snippet is sent anyway, and Claude Code queues it as it does typed text (my call).
- **What a click does:** each snippet is either **Send** or **Insert** (my call).
  - **Send** (the default) types the text and presses Enter, the same way the input box sends: a bracketed paste when the text has more than one line, then Enter separately.
  - **Insert** types the text without Enter, so you can finish it in the terminal.
- **Feedback:** a short "Sent" flash on the button (respecting reduced motion). Nothing else changes.
- **The list's foot:** "+ New snippet" opens Settings at Prompt snippets with a new empty snippet. "Edit snippets…" opens the section.
- **No snippets yet:** the list says "No snippets yet." and offers "+ New snippet".
- **Shown in:** the tile view (every tile size where the control row shows), pop-out and full screen. It follows the control row wherever Plan 4/5 placed it.

## 4. Settings › Prompt snippets

- **The section:** a new section in the nav, after Keyboard shortcuts, titled "Prompt snippets", and searchable like the others.
- **The list:** one row per snippet, with its name, the first line of its text (muted), a Send/Insert marker and its scope (Global / the project's name).
  - Rows reorder by drag, with Alt+↑/↓ on a focused row as the keyboard way.
  - The order is the order in the tile list.
- **Editing:** a row expands into an inline editor with these parts:
  - **Name**, required, up to 40 characters, and the label in the list.
  - **Text**, multi-line and required.
  - **When clicked:** Send / Insert.
  - **Show in:** All projects / a project chosen from the known projects (the ones in Mainframe's project list).
  - **Delete**, which needs no confirmation and has an **Undo** in a small note for 5 s (my call).
  - Changes save as you type, throttled like the theme editor.
- **New snippet:** adds a row at the top with its editor open.
- **Starting content:** a fresh install starts with one snippet, "Run tests", with the text "Run the tests and fix failures", Send, All projects. It comes from the brief, and can be edited or deleted. It's seeded once only: deleting it never brings it back (my call).

## 5. Data

- `settings.json` key `snippets`: a list of `{id, name, text, mode: "send"|"insert", project: string|null}`, in display order.
  - `project` is the project folder path, the same key the project list uses.
  - Seeding is marked by `snippetsSeeded: true`.
- Unreadable settings: snippets work from memory for the session only (Plan 9's rule), and no seed is written.

## 6. Constraints

- **Wording:** plain words, US spelling, never "field" or "sideline".
- **Theme:** all colors from theme variables, and font sizes scaled (the Plan 9 guards).
- **Reduced motion:** honored.
- **Escaping:** the text is sent exactly as written. No escaping is needed beyond the input box's paste handling.

## 7. Calls I made (for the user to check)

- Per-tile Snippets button. The List view sidebar waits for the List view.
- Snippets are disabled while Claude waits on a permission or question, and sent (queued) while Working.
- Send (with Enter) or Insert (without) per snippet.
- Project snippets come first, then global ones.
- Delete with Undo instead of a confirmation.
- One starting snippet, "Run tests".
- No variables, no shortcut, no multi-session send.

## 8. Left to the builder

- The component structure and where the button sits in each control-row placement.
- How "waiting on a prompt" is told apart from plain "your turn" (Plan 2's status data).
- Tests:
  - vitest for ordering/scope, the send/insert payloads, the disabled rule, seeding and the editor model;
  - pytest only if the backend changes.
