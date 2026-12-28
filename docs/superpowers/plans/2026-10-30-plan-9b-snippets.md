# Prompt snippets (Plan 9b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Saved prompts sent to a session with one click from each tile's control row, edited in a new Settings section.

**Architecture:** Snippets live in `settings.json` (key `snippets`) behind Plan 9's `SettingsProvider`. A pure model (`web/src/snippets/model.ts`) covers ordering/scope, payloads and the disabled rule. A `SnippetsButton` is added to `Controls`, and a `SnippetsCard` is registered in the Settings `CARDS` registry under a new `snippets` section.

**Tech Stack:** React 19 + TypeScript, vitest. No backend change expected (settings.json already keeps unknown keys).

**Spec:** `docs/superpowers/specs/2026-10-30-prompt-snippets-design.md`

## Global Constraints

- A snippet never goes to a session whose status is `permission`. Sent while `working` (Claude queues it).
- **Send** = the input box's `submitText` (body, then Enter 40 ms later). **Insert** = the body only (bracketed paste when it has more than one line).
- Copy, verbatim from the spec:
  - "Snippets", "+ New snippet", "Edit snippets…", "No snippets yet.", "Sent", "Prompt snippets", "Snippets can't answer Claude's question"
  - "When clicked", "Send", "Insert", "Show in", "All projects", "Global", "Delete", "Undo"
- Seed once: `{name: "Run tests", text: "Run the tests and fix failures", mode: "send", project: null}`, then `snippetsSeeded: true`. Never re-seeded, and never written while settings are session-only.
- Name 1–40 chars, required. Text required.
- Plan 9 guards hold: no color literals, scaled font sizes. Reduced motion honored. US spelling. Never "field"/"sideline" in UI copy.
- Commit subjects `v0.9.2: Plan 9b task N: …`; the last task bumps to 0.9.3.

## Review Focus

1. **A permission prompt arrives while the list is open:** the click must not send. The rule is checked at click time, not only at render. → Task 2 test "no send once permission arrives".
2. **Multi-line Insert:** it must not submit (bracketed paste, no `\r`). → Task 1 test "insert never submits".
3. **A project's folder renamed or gone:** its snippets still show in Settings (scope shows the folder name) and never in other projects' lists. → Task 1 test "scope by folder".
4. **Deleting and then closing Settings before Undo:** the delete stands, and Undo after a close does nothing harmful. → Task 3 test "undo window".
5. **Reordering while a throttled text edit is pending:** neither change is lost. → Task 3 test "reorder keeps pending edit".

---

### Task 1: Snippet model and settings field

**Files:** Create `web/src/snippets/model.ts` (+ `model.test.ts`). Modify `web/src/theme/settings.ts` (`Settings.snippets`, `snippetsSeeded`; `readSettings` validates and drops bad entries) and `web/src/theme/SettingsContext.tsx` (seed once when ready and not session-only).

**Produces:**
- `type Snippet = {id: string, name: string, text: string, mode: "send"|"insert", project: string|null}`.
- `snippetsFor(all: Snippet[], folder: string|null) -> Snippet[]` returns the project's snippets first (in stored order), then the global ones.
- `snippetPayload(s: Snippet) -> {body: string, submit: "\r" | null}` reuses `composeSend` from `web/src/tiles/compose.ts`.
- `canSend(status: SessionStatus | null, live: boolean) -> boolean`: false when not live or state is `permission`.
- `SEED_SNIPPET`, `seedPatch(settings) -> Partial<Settings> | null`.
- `newSnippet() -> Snippet` (fresh id, empty name/text, send, global).
- `moveSnippet(list, id, delta) -> Snippet[]`.

- [x] **Step 1:** Write the failing tests: "scope by folder", "insert never submits", "send submits once", "no send on permission", "seed once", "readSettings drops bad snippets", "move clamps".
- [x] **Step 2:** Run `npm --prefix web test -- --run snippets theme`. Expect FAIL.
- [x] **Step 3:** Implement.
- [x] **Step 4:** Full vitest and build green.
- [x] **Step 5:** Commit `v0.9.2: Plan 9b task 1: snippet model`.

### Task 2: Snippets button on tiles

**Files:** Create `web/src/snippets/SnippetsButton.tsx` and `snippets.css`. Modify `web/src/tiles/Controls.tsx` (both `placement` up/down), `web/src/tiles/Tile.tsx` (pass folder, status and a `send(data)`), `web/src/App.tsx` (open Settings at a section, optionally with a new snippet), `web/src/settings/SettingsPage.tsx` (an `initial` section and a `newSnippet` flag).

- **The list:** a button labeled "Snippets" opens a list in the Dropdown style, listing `snippetsFor(...)`.
  - A click checks `canSend` at that moment, writes the payload through the tile's client, flashes "Sent" (no animation under reduced motion) and closes the list.
  - The list's foot has "+ New snippet" and "Edit snippets…".
  - The empty state is "No snippets yet."
- **Disabled state:** with the tooltip "Snippets can't answer Claude's question" when `!canSend`, and while the list is open it shows the same note in place of rows.
- **Keys:** Esc closes the list first (preventDefault, so Esc never reaches Claude while the list is open). Keys go back to the terminal after close.
- [x] **Step 1:** Write the failing tests: "no send once permission arrives" (click-time check through a pure handler), "insert writes body only", "list order project first".
- [x] **Step 2:** FAIL.
- [x] **Step 3:** Implement. Do a headless visual check on a dark and a light theme, then delete the screenshots.
- [x] **Step 4:** All suites and the build green.
- [x] **Step 5:** Commit `v0.9.2: Plan 9b task 2: snippets on tiles`.

### Task 3: Settings › Prompt snippets, version and acceptance

**Files:** Create `web/src/settings/SnippetsCard.tsx` (+ the editor model test). Modify `web/src/settings/sections.tsx` (new `snippets` section after shortcuts; CARDS row; search entries), the version files (0.9.3) and `docs/spike-results.md`.

- **Rows:** name, first line of the text (muted), Send/Insert marker, scope (Global / project name; a missing folder shows its last path part).
- **Editing:** a row expands into the inline editor (Name, Text, When clicked, Show in, Delete). Text writes are throttled like the theme token editor (250 ms, flushed on blur, on close and before reorder or delete).
- **Reordering:** drag, or Alt+↑/↓ on a focused row.
- **New snippet:** adds a row at the top with its editor open. When the page was opened with `newSnippet`, it does this on open and focuses Name.
- **Delete:** removes the row at once and shows "Deleted · Undo" for 5 s. After 5 s, or once the page closes, the delete is final.
- [x] **Step 1:** Write the failing tests: "undo window", "reorder keeps pending edit", "name required and capped at 40", "search finds snippets section".
- [x] **Step 2:** FAIL.
- [x] **Step 3:** Implement.
- [x] **Step 4:** Bump to 0.9.3 in `mainframe/__init__.py`, `pyproject.toml`, `web/package.json`, the top two `package-lock` entries, `web/src/version.ts` and `tests/test_app.py`. Add "Plan 9b acceptance (snippets), 2026-10-30" to `docs/spike-results.md` with these rows, all pending:
  - send
  - insert
  - disabled on permission
  - project vs global order
  - new/edit/reorder/delete+undo
  - seed snippet
  - Esc closes list without reaching Claude
- [x] **Step 5:** All suites and the build green. Commit `v0.9.3: Plan 9b snippets ready for acceptance`.
