# Agents (Plan 8): design

**Status:** agreed with the user on 2026-10-29 through the clickable mockup `docs/design/prototypes/agents.html`. The mockup sets the look and motion. This document sets the behavior.

**Relation to the main spec** (`2026-10-27-mainframe-design.md` §6 item 7): the user narrowed the agents view to live progress. The subagent tree with tokens, the history of finished agents and the agent library are dropped (see §2).

## 1. Why

- Claude often runs subagents and background commands. The user checks on them "to see their progress".
- What they want to know: **what each one is doing now, and whether it's done**. Once one is done, they don't care about it any more: "I don't care if one is done, just more to track progress while they're working."
- The user's picture: "an agent icon with the number… you click on it and it shows you active agents". The icon is a secret agent (hat, dark glasses, turned-up collar), from the user's example image.

## 2. Goals, non-goals and anti-goals

**Goals**
- At a glance: how many agents are working in each session, and in all sessions together.
- One click: the list of working agents, each with its task and what it's doing right now.
- Finished agents leave the list by themselves.

**Non-goals** (the user's call)
- A tree of subagents, token counts per agent, or what a finished agent did.
- Alerts or sounds when an agent finishes.
- An agent library.
- Agents in Claude sessions outside Mainframe.

**Anti-goals**
- Slowing Claude down. No blocking hook is added per tool call (each Python hook costs 0.5–0.8 s on the network-share venv).
- A list that flickers or replays animations every time it updates.
- Agents that stay listed after they've finished (a stale "working" list is worse than none).
- Typing into or stopping any agent. The view only reads.

## 3. The agent chip

- **Look:** the spy icon and the number of working agents, on a small dark pill. A green dot pulses on its corner while agents work. When the number changes, the chip gives a small bump (respecting reduced motion).
- **On each tile:** in the header, next to the status pill, counting that session's agents. Hidden when the session has none.
- **In the top bar:** left of Catch up, counting every session's agents. Hidden when no session has any.
- **Tooltip:** "Agents working in this session" / "Agents working in every session".
- **Narrow tiles:** the tile chip stays visible until the header's fold-into-⋯ step (Plan 6) folds it; folded, the ⋯ menu shows "Agents (N)", which opens the same list (my call).
- **Minimized sessions** show no chip; the top-bar chip covers them (my call).

## 4. The list

- **Opening:** a click on a chip drops a list under it. A click outside, Esc, or the chip again closes it. Only one list is open at a time.
- **Title:** "Agents working · <session name>" or "Agents working · every session".
- **One row per working agent or background command,** oldest first:
  - a dot: round and green for an agent, square and blue for a background command, softly breathing
  - the task: the agent's description ("Security review of auth") or the command ("npm run build"); in the top-bar list, preceded by the session's name in its project color
  - the kind, in small muted text: the agent type ("Explore", "code-reviewer") or "background command"
  - how long it has run ("44s", "5m 16s"), ticking
  - what it's doing now, on the second line after "› " in the terminal font: the latest step (§5)
- **Updates** change the text in place. A row only animates when it leaves (slides right and fades, about 300 ms). New rows just appear.
- **Empty:** "No agents working." (for a list left open as the last one finishes; the chip then hides when the list closes).
- **Clicking a row** in the top-bar list focuses that session (promoting it if minimized), like Catch up's Open. In a tile's list, a row click does nothing (my call).
- **Nested agents** (an agent started by an agent) are listed like any other, flat (my call).
- **What's listed** (my call): subagents (including background ones and those a workflow starts) and background shell commands. A workflow run itself is one row ("workflow"). Monitor watches are not listed: they wait rather than work.
- **Many rows:** the list shows up to 8 rows and scrolls past that; the chip number is always the full count (my call).

## 5. What "doing now" says

The latest step of the agent, as a short phrase (my call on the wording):
- reading a file → "Reading <file name>"
- editing or writing a file → "Editing <file name>"
- running a command → "Running <command, first line>"
- searching files or text → "Searching for <pattern>"
- web search or fetch → "Searching the web for <query>" / "Reading <site>"
- starting another agent → "Starting an agent: <description>"
- anything else → the tool's name
- before its first step, or between steps while it thinks → "Thinking…"
- a background command shows the last line of its output.

Long phrases are cut with an ellipsis to the row's width.

## 6. Data (from the 2026-10-29 check on Claude Code 2.1.312)

- **Agent start and stop:** Mainframe already receives `SubagentStart` and `SubagentStop` hooks. They carry the session, `agent_id` and `agent_transcript_path`. `agent_type` is often empty; the agent's `agent-<id>.meta.json` next to its transcript (`~/.claude/projects/<proj>/<session>/subagents/`) has `agentType`, `description` and, once done, `"finished": true`.
- **Background agents and commands:** the session's transcript records their launch (`async_launched` with an agent id; a background command's id and output file) and their end (a `<task-notification>` line with `completed` or `failed`).
- **What it's doing now:** read the latest `tool_use` from the agent's own transcript, about once a second, only while it's listed. Background commands: the last line of their output file.
- **Finished:** any of the stop hook, `finished: true`, or the task notification removes the row. When a tile's Claude process ends or is restarted, all its rows go (the process took them with it).
- **Rows belong to the tile, not to Claude's session id** (my call). `/clear` and `/resume` switch Claude's session inside the same process, and background work started before them keeps running: those rows stay, and Mainframe keeps reading their own files (agent transcript, meta, output file) until they finish.
- **Noticing background commands:** they fire no hook, so while a session is Working Mainframe checks the tail of its transcript every 2 seconds for launches and end notices, and once more when it stops (my call). A new background command can take up to 2 seconds to appear.
- **No new hooks** (my call, from the anti-goal): no PreToolUse/PostToolUse.

## 7. Constraints

- **Speed:** polling reads only file tails: each listed agent's transcript, and the transcript of a session that is Working. With no session working and no agents listed, nothing is polled.
- **Ownership:** reading only. Mainframe never writes to Claude's files.
- **Wording:** plain words, never "field" or "sideline"; US spelling.
- **Reduced motion:** no pulse, bump, breathe or slide.
- **Format drift:** the transcript and meta formats are internal to Claude Code. Unknown shapes are skipped, never raised; when a step can't be read, the row says "Working…".

## 8. Calls I made (for the user to check)

- The chip folds into ⋯ on narrow tiles; minimized sessions have no chip of their own.
- Clicking a row in the top-bar list jumps to that session.
- Nested agents are listed flat.
- The "doing now" phrases in §5.
- No new hooks; about a 1-second lag on "doing now", and up to 2 seconds for a new background command to appear.
- Rows belong to the tile: `/clear` or `/resume` keeps still-running background work listed.
- Workflow runs are one row plus their agents; Monitor watches aren't listed; the list scrolls past 8 rows.

## 9. Left to the builder

- How the hub tracks agents and sends them (message shapes), and the polling mechanism.
- The SVG for the spy icon (the mockup's is a starting point).
- Tests: pytest for parsing meta, transcripts, notifications and the phrases; vitest for the chip counts, list order and the in-place update model.
