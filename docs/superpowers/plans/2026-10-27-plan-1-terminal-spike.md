# Plan 1 — Terminal spike (go/no-go) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a desktop window that runs one real `claude` session in xterm.js and feels as good as Windows Terminal. The same session also feeds hook and status-line events to Mainframe without disturbing OldApp.

**Architecture:**
- **Python backend:**
  - Owns each `claude` process through ConPTY (pywinpty).
  - Streams the bytes over a localhost WebSocket guarded by a token.
  - Launches each session with a per-session `--settings` file, whose hooks and status-line wrapper call `python -m mainframe.bridge`.
- **React + xterm.js frontend:** built by Vite and shown in a pywebview (WebView2) window.

This plan is spec build-order step 1. Its result decides whether the stack holds.

**Tech Stack:**
- Python 3.14, pywinpty, websockets, pywebview, pytest + pytest-asyncio.
- Node 24, Vite, React 18 + TypeScript, @xterm/xterm, @xterm/addon-fit, @xterm/addon-webgl, vitest.

**Spec:** `docs/superpowers/specs/2026-10-27-mainframe-design.md` (sections 3, 4, 4a, 7.1)

**Roadmap.** One plan per spec build-order step. Each later plan is written when the previous one lands:
1. **This spike**
2. Tiles, status and alerts
3. S/M/L, pop-out and full screen
4. Controls and usage meters
5. History, search, Ctrl+K and shortcuts
6. Restore, layouts and adopting outside sessions
7. Agents view
8. Customization and themes
9. Tray, Explorer menu and installer

## Global Constraints

**Platform and tooling**
- Windows 11 only. Python `>=3.14`. All Python deps go in `pyproject.toml`; frontend deps in `web/package.json`.
- Never call `Path.resolve()` on paths that may be on `D:`, because it turns them into UNC. Use `Path.absolute()`.

**Claude settings safety**
- Mainframe **never edits `~/.claude/settings.json`**. It only reads it, to find the user's existing `statusLine` command.
- Bridge (hook/status-line) processes must **always exit 0**, must **never print anything for hook events**, and must **never raise**. Errors go to `%APPDATA%\Mainframe\bridge.log`.
- The wrapped user status-line command gets a **2-second timeout**. OldApp uses the same value.

**Naming and versions**
- App id and display name live in one place, `mainframe/app.py` (`APP_ID = "Mainframe"`, `APP_NAME = "Mainframe"`). The data dir is `%APPDATA%\<APP_ID>`.
- Version `0.1.0` lives in `mainframe/__init__.py` (`__version__`) and in `web/package.json`. Commit subjects start with `v0.1.0:`. When the plan lands, bump both to `0.1.1` and say so.

**Security**
- The WebSocket binds to `127.0.0.1` only, on a random free port.
- Every connection must present a 32-byte hex token as the query parameter `?token=`. Connections without it are closed with code 4401.

**Git**
- Work on branch `plan-1-spike`. Tick this plan's checkboxes in the same commit that completes each task.

## Review Focus

1. **`claude` not on PATH, or a `.cmd` shim.** Spawning must resolve it with `shutil.which("claude")`. If that finds nothing, show a readable message in the terminal rather than crashing. Test: Task 2 `test_spawn_missing_executable_reports_error`.
2. **Multi-byte UTF-8 split across reads** (emoji, box drawing, ⎿). The output must not turn into replacement characters. Test: Task 3 `test_output_utf8_split_across_chunks`.
3. **Session folder on the D: network share.** cwd and the settings path must be passed through untouched; no UNC rewriting. Test: Task 5 `test_settings_path_not_unc`.
4. **User has no `statusLine` configured, or it hangs or fails.** The wrapper prints nothing, or prints Mainframe's fallback, and still exits 0 within about 2 s. Test: Task 5 `test_statusline_wrapper_timeout_exits_zero`.
5. **Output floods** (e.g. `cat` of a large file or a long test run). The UI must stay responsive and output must not be lost or reordered. Test: Task 3 `test_flood_output_order_preserved`.

---

### Task 1: Project scaffold

**Files:**
- Create: `pyproject.toml`, `mainframe/__init__.py`, `mainframe/app.py`, `tests/test_app.py`
- Create: `web/` via Vite's react-ts template; `web/src/version.ts`
- Modify: `.gitignore` (it already ignores `.venv/`, `node_modules/`, `web/dist/`)

**Interfaces:**
- Produces: `mainframe.__version__: str`, `mainframe.app.APP_ID`, `mainframe.app.APP_NAME`, and `mainframe.app.data_dir() -> Path`, which returns `%APPDATA%\<APP_ID>` and creates it if missing.

- [x] **Step 1: Create the venv and pyproject.**
  - `python -m venv .venv`
  - `pyproject.toml` declares `requires-python = ">=3.14"`, with deps `pywinpty`, `websockets>=13`, `pywebview>=5`, and dev deps `pytest>=8` and `pytest-asyncio`.
  - Run `.venv\Scripts\pip install -e .[dev]`.
  - **Expected:** install succeeds. If pywinpty has no 3.14 wheel, stop and report: it's a stack risk.
- [x] **Step 2: Write the failing test.** `test_data_dir_under_appdata`:
  ```python
  monkeypatch.setenv("APPDATA", str(tmp_path))
  assert data_dir() == tmp_path / "Mainframe"
  assert data_dir().is_dir()
  ```
  Also `test_version_is_0_1_0`: `assert mainframe.__version__ == "0.1.0"`.
- [x] **Step 3: Run `pytest -q`.** Expected: FAIL (module missing).
- [x] **Step 4: Implement** `mainframe/__init__.py` and `mainframe/app.py` as in Interfaces.
- [x] **Step 5: Run `pytest -q`.** Expected: 2 passed.
- [x] **Step 6: Set up the frontend.**
  - Run `npm create vite@latest web -- --template react-ts`, then in `web/`: `npm i @xterm/xterm @xterm/addon-fit @xterm/addon-webgl` and `npm i -D vitest`.
  - Set `"version": "0.1.0"` in `web/package.json`. `web/src/version.ts` exports `VERSION = "0.1.0"`.
  - Run `npm run build` in `web/`. **Expected:** `web/dist/index.html` exists.
- [x] **Step 7: Commit** `v0.1.0: scaffold backend package and web app`.

### Task 2: PTY session

**Files:**
- Create: `mainframe/pty/__init__.py`, `mainframe/pty/session.py`, `tests/pty/test_session.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `class PtySession`:
  - `__init__(self, argv: list[str], cwd: str, cols: int = 120, rows: int = 32, env: dict | None = None)`
  - `start(self) -> None`
  - `read(self, timeout: float = 0.05) -> bytes`. Non-blocking-ish; returns `b""` when there's nothing to read.
  - `write(self, data: str) -> None`
  - `resize(self, cols: int, rows: int) -> None`
  - `is_alive(self) -> bool`
  - `kill(self) -> None`
  - `exit_code: int | None`
  - `resolve_claude() -> str | None` (module function): `shutil.which("claude")`.

- [x] **Step 1: Write the failing tests:**
  - **`test_echo_roundtrip`:** spawn `["cmd", "/c", "echo hello-mf"]` and read until the process exits. Assert `b"hello-mf" in output`.
  - **`test_write_reaches_child`:** spawn `["python", "-c", "print(input()[::-1])"]`, `write("abc\r\n")`, read. Assert `b"cba"` appears.
  - **`test_resize_does_not_raise`:** `resize(100, 40)` on a live `cmd` session, then `is_alive()` is True, then `kill()`.
  - **`test_spawn_missing_executable_reports_error`:** `PtySession(["no-such-exe-mf"], cwd=str(tmp_path)).start()` raises `FileNotFoundError` whose message names the executable.
- [x] **Step 2: Run `pytest tests/pty -q`.** Expected: FAIL (import error).
- [x] **Step 3: Implement `PtySession`** on `winpty.PtyProcess.spawn(argv, cwd=..., dimensions=(rows, cols), env=...)`. Reads go through a background thread into a `queue.Queue[bytes]`, so `read()` never blocks the caller. Resolve `argv[0]` with `shutil.which` before spawning, and raise `FileNotFoundError` if it's missing.
- [x] **Step 4: Run `pytest tests/pty -q`.** Expected: 4 passed.
- [x] **Step 5: Commit** `v0.1.0: ConPTY session wrapper`.

### Task 3: WebSocket session server

**Files:**
- Create: `mainframe/server/__init__.py`, `mainframe/server/protocol.py`, `mainframe/server/hub.py`, `tests/server/test_hub.py`

**Interfaces:**
- Consumes: `PtySession` (Task 2).
- Produces:
  - **Client → server JSON messages:**
    - `{"t":"spawn","cwd":str,"cols":int,"rows":int}`
    - `{"t":"input","sid":str,"data":str}`
    - `{"t":"resize","sid":str,"cols":int,"rows":int}`
    - `{"t":"kill","sid":str}`
  - **Server → client JSON messages:**
    - `{"t":"spawned","sid":str}`
    - `{"t":"output","sid":str,"data":str}` (UTF-8 text, decoded incrementally)
    - `{"t":"exit","sid":str,"code":int|None}`
    - `{"t":"error","sid":str|None,"message":str}`
  - `class Hub`:
    - `__init__(self, argv_factory: Callable[[str, str], list[str]], token: str)`. `argv_factory(sid, cwd)` returns the argv for a new session; Task 6 swaps it for the real `claude` launcher.
    - `async serve(self, host="127.0.0.1", port=0) -> int` returns the bound port.
    - `async close(self) -> None` kills all sessions.

- [x] **Step 1: Write the failing tests** (pytest-asyncio, a real `websockets` client):
  - **`test_rejects_missing_token`:** connecting without `?token=` closes with code 4401.
  - **`test_spawn_and_output`:** use an `argv_factory` returning `["cmd","/c","echo hub-ok"]`. Send spawn, receive `spawned` then output containing `hub-ok`, then `exit`.
  - **`test_input_roundtrip`:** use the reverse-echo python child from Task 2. Send `input` and get the reversed text back.
  - **`test_output_utf8_split_across_chunks`:** the child writes `"⎿ ✓ 🛰"` as raw bytes in 1-byte flushes. The joined `output` data equals `"⎿ ✓ 🛰"`, with no `\ufffd`.
  - **`test_flood_output_order_preserved`:** the child prints lines `0..19999`. The client receives them all, in order.
- [x] **Step 2: Run `pytest tests/server -q`.** Expected: FAIL.
- [x] **Step 3: Implement `Hub`.**
  - Keep one `codecs.getincrementaldecoder("utf-8")(errors="replace")` per session.
  - A per-session asyncio task polls `PtySession.read` and coalesces chunks every ≤16 ms into one `output` message, so floods don't swamp the UI.
  - Send `exit` when `is_alive()` turns False.
- [x] **Step 4: Run `pytest tests/server -q`.** Expected: 5 passed.
- [x] **Step 5: Commit** `v0.1.0: websocket hub for pty sessions`.

### Task 4: Terminal pane (frontend)

**Files:**
- Create: `web/src/net/hubClient.ts`, `web/src/net/hubClient.test.ts`, `web/src/TerminalPane.tsx`
- Modify: `web/src/App.tsx`

**Interfaces:**
- Consumes: the Task 3 protocol. The page URL carries `?port=<n>&token=<hex>&cwd=<path>`.
- Produces:
  - `class HubClient(url: string)`: `spawn(cwd, cols, rows): Promise<string /*sid*/>`, `send(sid, data)`, `resize(sid, cols, rows)`, `onOutput(sid, cb)` and `onExit(sid, cb)`.
  - `<TerminalPane client cwd />`: a full-size xterm with the fit and WebGL addons, the Cascadia Code → Consolas font stack, and 10 000 lines of scrollback.

- [x] **Step 1: Write the failing vitest tests** against a fake WebSocket:
  - **`spawn resolves with sid from spawned message`.**
  - **`output is routed only to its sid's listener`.**
  - **`resize sends {"t":"resize",...}`.**
- [x] **Step 2: Run `npx vitest run`.** Expected: FAIL.
- [x] **Step 3: Implement `HubClient`, then `TerminalPane`.**
  - `term.onData → client.send`.
  - A ResizeObserver runs `fit()` and then `client.resize`.
  - If WebGL fails to load, fall back to the DOM renderer.
- [x] **Step 4: Run `npx vitest run`.** Expected: 3 passed. Then `npm run build` succeeds.
- [x] **Step 5: Commit** `v0.1.0: xterm terminal pane and hub client`.

### Task 5: Bridge: hooks and status-line wrapper

**Files:**
- Create: `mainframe/bridge/__init__.py`, `mainframe/bridge/__main__.py`, `mainframe/bridge/settings.py`, `tests/bridge/test_bridge.py`, `tests/bridge/test_settings.py`
- Reference (don't import): `D:\Git\OldApp\app\bridge\bridge.py` (`handle_hook`, `handle_statusline`, `main`). Same behavior, Mainframe's own spool.

**Interfaces:**
- Produces:
  - **CLI:**
    - `python -m mainframe.bridge hook <sid>` reads hook JSON from stdin, appends `{"kind":"hook","sid":sid,"at":<epoch>,"data":{...}}` to `data_dir()/spool.jsonl`, and prints nothing.
    - `python -m mainframe.bridge statusline <sid>` appends `{"kind":"status","sid":sid,...}`, runs the user's status-line command with the same stdin (2 s timeout), and prints its stdout, or prints nothing if there's no user command.
  - `main(argv: list[str], stdin, stdout, home: Path) -> int`. It always returns 0.
  - `write_session_settings(sid: str, home: Path, python_exe: str) -> Path`. It writes `home/sessions/<sid>/settings.json` and returns its path. That file contains:
    - `hooks`: SessionStart, UserPromptSubmit, Stop, Notification, SubagentStart, SubagentStop, PreToolUse, SessionEnd. Each is a `command` hook running `"<python_exe>" -m mainframe.bridge hook <sid>`.
    - `statusLine`: `{"type":"command","command":"\"<python_exe>\" -m mainframe.bridge statusline <sid>"}`.
  - `user_statusline_command(claude_home: Path) -> str | None`. It reads `statusLine.command` from `claude_home/settings.json` and returns None if it's missing or unreadable.

- [x] **Step 1: Write the failing tests:**
  - **`test_hook_appends_spool_and_prints_nothing`:** stdout stays `""`, and the spool has 1 line with `kind == "hook"` and the right sid.
  - **`test_hook_bad_json_exits_zero`:** stdin `"{not json"` returns 0 and nothing is printed.
  - **`test_statusline_forwards_user_command`:** fake the user command `python -c "import sys;print('BUDDY:'+sys.stdin.read()[:5])"`. stdout starts with `BUDDY:{"ses`.
  - **`test_statusline_wrapper_timeout_exits_zero`:** the user command sleeps 5 s. `main` returns 0 in under 3 s and the spool still has the status line.
  - **`test_statusline_no_user_command_prints_nothing`.**
  - **`test_settings_contains_all_hooks_and_statusline`:** the 8 hook event keys plus `statusLine.command` contains the sid.
  - **`test_settings_path_not_unc`:** with `home = Path("D:/Git/x")` (monkeypatched mkdir/write), the returned path's string starts with `D:`.
  - **`test_never_touches_user_settings`:** the mtime and bytes of a temp `claude_home/settings.json` are unchanged after `write_session_settings` and a bridge run.
- [x] **Step 2: Run `pytest tests/bridge -q`.** Expected: FAIL.
- [x] **Step 3: Implement** the bridge and settings writer. Spool appends must be whole lines, written with a single `write` call. Check the 8 event names against https://code.claude.com/docs/en/hooks.md before writing them. An event name Claude doesn't know could make it reject the settings file, so drop any name that isn't listed and note it in the commit message.
- [x] **Step 4: Run `pytest tests/bridge -q`.** Expected: 8 passed.
- [x] **Step 5: Commit** `v0.1.0: hook/statusline bridge and per-session settings`.

### Task 6: Desktop shell: one real Claude session

**Files:**
- Create: `mainframe/__main__.py`, `mainframe/launcher.py`, `tests/test_launcher.py`
- Modify: `web/src/App.tsx` (reads `port`/`token`/`cwd` from the URL and renders one `TerminalPane`)

**Interfaces:**
- Consumes: `Hub` (Task 3), `write_session_settings` (Task 5), `resolve_claude` (Task 2), `data_dir` (Task 1).
- Produces:
  - `claude_argv(sid: str, cwd: str, home: Path) -> list[str]` returns `[<claude>, "--settings", <settings path>]`.
  - `python -m mainframe [folder]`:
    - starts the Hub on a free port with a fresh `secrets.token_hex(32)`
    - opens a pywebview window titled `Mainframe 0.1.0`, 1400×900, loading `web/dist/index.html?port=..&token=..&cwd=..`
    - kills all sessions when the window closes (tray behavior comes in Plan 9)

- [x] **Step 1: Write the failing tests:**
  - **`test_claude_argv_uses_settings_file`:** with `resolve_claude` monkeypatched to `"C:/x/claude.exe"`, argv is `["C:/x/claude.exe", "--settings", <home>/sessions/<sid>/settings.json]`, and that file exists.
  - **`test_claude_argv_missing_claude_raises`:** with `resolve_claude` returning None, it raises `FileNotFoundError("claude")`.
- [x] **Step 2: Run `pytest tests/test_launcher.py -q`.** Expected: FAIL.
- [x] **Step 3: Implement** `launcher.py` and `__main__.py`. Run the Hub's asyncio loop in a background thread, and keep pywebview on the main thread.
- [x] **Step 4: Run the full suite and build.**
  - Run `pytest -q && cd web && npx vitest run && npm run build`.
  - **Expected:** everything passes.
  - Then run `.venv\Scripts\python -m mainframe D:\Git\Mainframe`. **Expected:** a window opens with Claude Code's welcome screen in the terminal.
- [x] **Step 5: Commit** `v0.1.0: desktop shell runs one claude session`.

### Task 7: Spike verdict (manual acceptance)

**Files:**
- Create: `docs/spike-results.md`

- [x] **Step 1:** Run Mainframe and Windows Terminal side by side on the same folder. Record pass/fail for each item, with notes:
  1. **Typing latency:** no perceptible lag versus Windows Terminal.
  2. **Rendering:** colors, bold and dim text, and box-drawing match.
  3. **Resizing:** resizing the window reflows Claude's interface correctly.
  4. **Keys:** Esc interrupts a turn, Ctrl+O toggles the detailed view, Shift+Enter makes a new line, and paste works (Ctrl+V and right-click).
  5. **Scrollback and floods:** scrollback holds a long session, and a test-run flood doesn't freeze the window.
  6. **Slash commands typed by hand work:** `/model`, `/effort high`, and `/rc` followed by `/rc` again.
  7. **Hooks:** `%APPDATA%\Mainframe\spool.jsonl` receives SessionStart, UserPromptSubmit, Stop and Notification events.
  8. **OldApp unaffected:** its own spool or widget still updates for this session, and the status line shows OldApp's output (proves `--settings` hooks run alongside the global ones).
  9. **Permission flow:** trigger a permission prompt. A Notification with `permission_prompt` arrives, and a PreToolUse event carrying the command arrives before it.
- [x] **Step 2: Write the verdict** at the top of `docs/spike-results.md`. **GO** means items 1–8 pass. Otherwise, **NO-GO** with the failing items and a proposed fallback (for example, the Tauri or Electron host).
- [x] **Step 3:** Bump the version to `0.1.1` in `mainframe/__init__.py`, `web/package.json` and `web/src/version.ts`, and update `test_version_is_0_1_0` to expect `0.1.1`. Run `pytest -q`. **Expected:** all pass.
- [x] **Step 4: Commit** `v0.1.1: spike results`. Then merge per the D:\Git rules: run `git branch -f master plan-1-spike`, `git switch master`, then the full tests, then delete the branch. There's no remote yet, so there's nothing to push.
