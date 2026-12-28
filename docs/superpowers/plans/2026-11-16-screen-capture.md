# Screen capture to a session: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Camera and record buttons on each session's top bar. You select a screen area; the PNG or MP4 is saved and its path is typed into that session's prompt without being sent.

**Architecture:**
- A new Python package, `gyrus/capture/`, does the selection overlay and the screenshot natively with WinForms and System.Drawing through pythonnet. Both are already in the bundle via pywebview, so no new dependency is needed.
- A bundled `ffmpeg.exe` handles the recordings.
- The page calls new `DesktopApi` methods. Python reports finished files back through `window.__gyrusCaptured(sid, path)`, and the page types the path into that session's terminal using the same insert path a file drop uses.

**Tech stack:** Python 3.14, pythonnet/WinForms, ffmpeg (LGPL build, `gdigrab` + `h264_mf`), React/TypeScript, vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-11-16-screen-capture-design.md`

## Global constraints

- The path is typed with `quotePaths` rules (quoted if it contains whitespace, one trailing space). **No Enter.**
- The capture folder is `%TEMP%\gyrus-captures\`. Names are `shot-YYYYMMDD-HHMMSS.png` and `rec-YYYYMMDD-HHMMSS.mp4`. Files older than 7 days are pruned at startup.
- Recording: no audio, about 30 fps, cursor included, capped at 120 s. Width and height are rounded down to even numbers. Use `h264_mf`, falling back to `mpeg4`, with `-movflags +faststart`. Stop by writing `q` to stdin.
- Only one recording at a time in the whole app.
- Gyrus is **not** hidden during capture.
- Tooltips: "Screenshot to this session" and "Record screen to this session". When disabled: "Recording in another session", or a tooltip saying ffmpeg is missing.
- ffmpeg is a pinned 64-bit Windows LGPL build (BtbN), checked by SHA-256. Its notice goes in `THIRD-PARTY-NOTICES.txt`.
- The bundled ffmpeg's folder is **appended** to every session's `PATH`.
- No new Python runtime dependency. `tkinter` and `PIL` stay excluded in `gyrus.spec`.
- The process is already per-monitor DPI aware (`splash.py:332`), so all coordinates are physical pixels on the virtual desktop. They can be negative.
- Bump the version (`gyrus/__init__.py`, `pyproject.toml`, `web/package.json`, `web/src/version.ts`) in the last task. Commit subjects start with the version.

## Review focus

1. **A selection on a monitor left of or above the primary one (negative coordinates), with mixed scaling.** The PNG and MP4 must show exactly the selected pixels. *Test:* the `region_from_drag` tests in Task 1 cover negative origins. Task 7 has a manual check.
2. **A session closes while recording.** ffmpeg must stop, the file must be deleted, and nothing is typed. *Test:* Task 3, `test_cancel_deletes_file`; Task 5, `onSessionGone`.
3. **The record button is clicked twice quickly, or a second session is clicked while one records.** There must be no second ffmpeg process. *Test:* Task 3, `test_second_start_refused`.
4. **A tiny drag of 1–3 px, or a drag that ends as a click.** Treat it as a cancel. Never send a 0×0 region to ffmpeg. *Test:* Task 1, `test_tiny_drag_is_cancel`.
5. **A path containing spaces (a user name with a space in `%TEMP%`).** It must be typed quoted. *Test:* Task 5, `insertPaths` quoting test.

---

### Task 1: Capture paths, regions, ffmpeg command (pure)

**Files:**
- Create: `gyrus/capture/__init__.py`, `gyrus/capture/core.py`
- Test: `tests/test_capture_core.py`

**Interfaces (produced):**
- `capture_dir(base: Path | None = None) -> Path`: by default `Path(tempfile.gettempdir()) / "gyrus-captures"`. Creates the folder.
- `new_capture_path(kind: Literal["shot","rec"], now: datetime, folder: Path) -> Path`: if the name already exists, add `-2`, `-3` and so on.
- `prune_captures(folder: Path, now: float, max_age_s: float = 7*86400) -> int`: returns the number deleted, and never raises.
- `Region = NamedTuple(x:int, y:int, w:int, h:int)`
- `region_from_drag(x0, y0, x1, y1, min_size: int = 4) -> Region | None`: normalizes the corners. Returns `None` if either side is smaller than `min_size`.
- `even_region(r: Region) -> Region | None`: rounds w and h down to even. Returns `None` if either becomes less than 2.
- `find_ffmpeg(frozen: bool, exe_dir: Path, which=shutil.which) -> Path | None`: when frozen, `exe_dir/"ffmpeg"/"ffmpeg.exe"`, otherwise `which("ffmpeg")`.
- `ffmpeg_argv(ffmpeg: Path, r: Region, out: Path, encoder: str = "h264_mf", fps: int = 30, max_s: int = 120) -> list[str]`

- [x] **Step 1: Write failing tests.**
  - `test_region_from_drag_normalizes`: `(10,20,5,8)` → `Region(5,8,5,12)`.
  - `test_negative_origin`: `(-1920,-200,-1000,300)` → `Region(-1920,-200,920,500)`.
  - `test_tiny_drag_is_cancel`: `(0,0,3,40)` → `None`.
  - `test_even_region`: `Region(0,0,101,51)` → `Region(0,0,100,50)`.
  - `test_ffmpeg_argv`: the result contains these, in this order:
    - `-f gdigrab -framerate 30 -offset_x -1920 -offset_y -200 -video_size 920x500 -i desktop`
    - `-t 120`
    - `-c:v h264_mf`
    - `-pix_fmt yuv420p`
    - `-movflags +faststart`
    - `-an`
    - `str(out)` last
    - `-y` present
  - `test_new_capture_path_names`: `datetime(2026,11,16,9,5,3)` → `shot-20261116-090503.png`. A second call with the same time gives `shot-20261116-090503-2.png`.
  - `test_prune_captures`: a file with mtime 8 days ago is deleted, a file 1 day old is kept. Returns 1.
  - `test_find_ffmpeg_frozen_and_dev`: uses `tmp_path` and a fake `which`.
- [x] **Step 2:** Run `.venv\Scripts\python -m pytest tests/test_capture_core.py -v`. Expected: it FAILS (import error).
- [x] **Step 3:** Implement `core.py` with the signatures above.
- [x] **Step 4:** Run the same command. Expected: PASS.
- [x] **Step 5:** Commit: `feat(capture): paths, regions, ffmpeg command`

### Task 2: Selection overlay and screenshot (WinForms)

**Files:**
- Create: `gyrus/capture/overlay.py`, `gyrus/capture/shot.py`
- Test: `tests/test_capture_shot.py`. This covers the logic around the native parts only, with the overlay and grab injected.

**Interfaces:**
- Consumes: `Region`, `region_from_drag`, `new_capture_path`, `capture_dir`.
- Produces:
  - `select_region(frozen_image: bool) -> Region | None`. It blocks until the user finishes or cancels, and runs on its own STA thread.
  - `grab_png(r: Region, out: Path) -> None`, using `Graphics.CopyFromScreen` and then `Bitmap.Save(..., ImageFormat.Png)`.
  - `take_screenshot(select=select_region, grab=grab_png, folder=None, now=datetime.now) -> str | None`. Returns the path, or `None` on cancel.
- Overlay behavior:
  - It is a borderless, topmost, `ShowInTaskbar=False` Form covering `SystemInformation.VirtualScreen`.
  - With `frozen_image=True`, it first copies the whole virtual screen into a bitmap, draws it dimmed (a 40% black wash), and draws the dragged rectangle undimmed.
  - With `frozen_image=False`, it is a translucent dim layer over the live screen (`Opacity≈0.35`) with the rectangle outlined.
  - Esc, right-click, or a release that `region_from_drag` rejects returns `None`.
  - The cursor is a crosshair.
- If WinForms calls can't run on pywebview's UI thread without blocking it, run the Form in its own thread with `ApartmentState.STA` and `Application.Run(form)`.

- [x] **Step 1: Write failing tests.**
  - `test_take_screenshot_saves_and_returns_path`: a fake `select` returns `Region(0,0,10,10)` and a fake `grab` writes bytes. The returned path is inside `tmp_path` and the file exists.
  - `test_take_screenshot_cancel_returns_none`: `select` returns `None` and `grab` is never called.
  - `test_take_screenshot_grab_error_returns_none_and_no_file`
- [x] **Step 2:** Run `pytest tests/test_capture_shot.py -v`. Expected: FAIL.
- [x] **Step 3:** Implement `take_screenshot`, `select_region` and `grab_png`.
- [ ] **Step 4:** Run the tests: PASS. Then a manual smoke test: `.venv\Scripts\python -c "from gyrus.capture.shot import take_screenshot; print(take_screenshot())"`. Drag on each monitor, then open the PNG and check it matches the selection. Also check that Esc prints `None`.
- [x] **Step 5:** Commit: `feat(capture): selection overlay and screenshot`

### Task 3: Recorder (ffmpeg process, outline, stop bar)

**Files:**
- Create: `gyrus/capture/recorder.py`, `gyrus/capture/recbar.py` (the outline and the floating bar)
- Test: `tests/test_capture_recorder.py`, using a fake `Popen`

**Interfaces:**
- Consumes: `find_ffmpeg`, `ffmpeg_argv`, `even_region`, `select_region(frozen_image=False)`, `new_capture_path`.
- Produces:

  ```python
  class Recorder:
      def __init__(self, ffmpeg: Path | None, popen=subprocess.Popen, select=select_region, chrome=RecChrome, folder=None, now=datetime.now): ...
      sid: str | None        # the session recording now, or None
      def start(self, sid: str, on_done: Callable[[str, str | None, str | None], None]) -> dict  # {"ok": bool, "error": str | None}
      def stop(self) -> None          # ends the recording; on_done(sid, path, None) once ffmpeg exits with the file finalized
      def cancel(self, sid: str) -> None  # session gone: kill ffmpeg, delete the file, on_done is NOT called
  ```

- `start` returns errors:
  - `"busy"` if a recording is already running.
  - `"no-ffmpeg"` if ffmpeg is missing.
  - `"cancelled"` if the selection was cancelled.
- A watcher thread waits for ffmpeg to exit. Exiting at the 120 s `-t` limit is the same as a stop. A non-zero exit, or a missing or empty file, calls `on_done(sid, None, "Recording failed")`.
- On the first start, run `ffmpeg -hide_banner -encoders` once and cache whether `h264_mf` is listed. If it isn't, use `mpeg4`.
- `RecChrome(region, on_stop)`:
  - Draws a 2 px red frame just *outside* the region, using four thin topmost layered windows.
  - Draws a small topmost bar with the elapsed `m:ss` time and a Stop button, outside the region. Try below the region, then above it, then on another monitor, then inside the region's top-right corner.
  - `close()` removes all of these.
  - The bar placement is a pure function, `bar_position(region, screens: list[Region], bar_w, bar_h) -> tuple[int,int]`, with its own tests.

- [x] **Step 1: Write failing tests.**
  - `test_start_runs_ffmpeg_with_even_region`
  - `test_second_start_refused`: a second `start` returns `{"ok":False,"error":"busy"}` and only one `Popen` call was made.
  - `test_stop_writes_q_and_reports_path`
  - `test_cancel_deletes_file`: the file is gone and `on_done` is not called.
  - `test_ffmpeg_failure_reports_error`
  - `test_no_ffmpeg`
  - `bar_position` tests:
    - Below the region when there's room.
    - Above it when the region touches the bottom.
    - On the other monitor when the region fills monitor 1 and monitor 2 exists.
    - Inside the top-right corner on a single, fully selected monitor.
- [x] **Step 2:** Run `pytest tests/test_capture_recorder.py -v`. Expected: FAIL.
- [x] **Step 3:** Implement it. Start ffmpeg with `CREATE_NO_WINDOW` and `stdin=PIPE`.
- [x] **Step 4:** Run the tests: PASS. Manual smoke test with a real ffmpeg on PATH: record 5 s, stop, and play the MP4.
- [x] **Step 5:** Commit: `feat(capture): screen recorder with stop bar`

### Task 4: Desktop API and session PATH

**Files:**
- Modify: `gyrus/desktop_api.py` (new methods next to `save_dropped`, around line 101)
- Modify: `gyrus/launcher.py:21` `session_env`
- Modify: `gyrus/__main__.py` to build the `Recorder` and pass it in, add the ffmpeg dir to `session_env`, and call `prune_captures` at startup
- Test: `tests/test_desktop_api.py`, `tests/test_launcher.py`

**Interfaces:**
- Consumes: `take_screenshot`, `Recorder`, `find_ffmpeg`, `prune_captures`, `capture_dir`.
- Produces, for JS (Task 5):
  - `DesktopApi.capture_screenshot(sid: str) -> None`: runs on `_spawn`. When done, evaluates `window.__gyrusCaptured(<sid json>, <path json>)`. Cancel sends nothing, and an error sends `window.__gyrusCaptureError(<sid>, <msg>)`.
  - `DesktopApi.start_recording(sid: str) -> dict`: `{"ok": bool, "error": str|None}`. While recording, it pushes `window.__gyrusRecording(<sid json or null>)` whenever the state changes. On finish it calls `__gyrusCaptured` or `__gyrusCaptureError`.
  - `DesktopApi.stop_recording() -> None`
  - `DesktopApi.cancel_recording(sid: str) -> None`
  - `DesktopApi.capture_status() -> dict`: `{"ffmpeg": bool, "recording": str|None}`
- `DesktopApi.__init__` gains `recorder=None` and `screenshot=None` (defaults to `take_screenshot`) for tests.
- `session_env(parent: dict, extra_path: Path | None = None) -> dict` appends `os.pathsep + str(extra_path)` to the existing `PATH` key (whatever its case), or sets it if there is none.

- [x] **Step 1: Write failing tests.**
  - `test_capture_screenshot_reports_path`: a fake screenshot returns `"C:\\t\\a b.png"`, and `FakeWindow.evaluate_js` gets `__gyrusCaptured("s1", "C:\\t\\a b.png")`. Use a synchronous `spawn`.
  - `test_capture_screenshot_cancel_sends_nothing`
  - `test_start_recording_busy_passthrough`
  - `test_session_env_appends_ffmpeg_dir`: for `{"Path": "C:\\x"}` the result's `Path` is `"C:\\x;D:\\ff"`.
  - `test_session_env_no_extra_unchanged`
- [x] **Step 2:** Run `pytest tests/test_desktop_api.py tests/test_launcher.py -v`. Expected: FAIL.
- [x] **Step 3:** Implement it. In `__main__.py`, the ffmpeg dir is `find_ffmpeg(...).parent`, only when it's the bundled one. The dev PATH copy is already on PATH.
- [x] **Step 4:** Run the full suite, `.venv\Scripts\python -m pytest -q`. Expected: all pass.
- [x] **Step 5:** Commit: `feat(capture): desktop API and ffmpeg on session PATH`

### Task 5: Typing captured paths into the session (web)

**Files:**
- Modify: `web/src/fileDrop.ts`. Add a per-session insert registry.
- Modify: `web/src/TerminalPane.tsx:98-99`. Register `(text) => { term.paste(text); term.focus(); }` for its sid on mount and unregister on unmount. The drop path uses the same function.
- Create: `web/src/capture.ts`. This is the bridge to `window.__gyrusCaptured`, `__gyrusCaptureError` and `__gyrusRecording`, plus a small store.
- Test: `web/src/fileDrop.test.ts`, `web/src/capture.test.ts`

**Interfaces (produced):**
- In `fileDrop.ts`:
  - `registerInsert(sid: string, insert: (text: string) => void): () => void`
  - `insertPaths(sid: string, paths: string[]): boolean`. Uses `quotePaths`. Returns false when no terminal is registered for that sid.
- In `capture.ts`:
  - `subscribeRecording(l: (sid: string | null) => void): () => void`
  - `recordingSid(): string | null`
  - `takeScreenshot(sid)`, `toggleRecording(sid)`, `onSessionGone(sid)`. These wrap the `pywebview.api` calls; when `pywebview` is absent they do nothing.
- `__gyrusCaptured(sid, path)` → `insertPaths(sid, [path])`. If that returns false, `showToast("Capture saved: " + path)`.
- `__gyrusCaptureError(sid, msg)` → `showToast(msg)`.
- `toggleRecording` shows a toast for the `start_recording` errors `"busy"` and `"no-ffmpeg"` (copy: "Recording needs ffmpeg"). `"cancelled"` is silent.

- [x] **Step 1: Write failing tests.**
  - `insertPaths quotes a path with spaces`: the registered fake receives `"\"C:\\a b\\x.png\" "`.
  - `insertPaths to an unknown sid returns false`
  - `unregister removes it`
  - `__gyrusCaptured with no terminal toasts the path`
  - `recording store notifies subscribers on __gyrusRecording`
- [x] **Step 2:** Run `cd web; npm test -- fileDrop capture`. Expected: FAIL.
- [x] **Step 3:** Implement it.
- [x] **Step 4:** Run `npm test`. Expected: all pass.
- [x] **Step 5:** Commit: `feat(capture): type captured paths into the session`

### Task 6: Top-bar buttons

**Files:**
- Modify: `web/src/tiles/headerFit.ts:3-6`. Add `"shot"` and `"rec"` to `HeadButtonId` and put them **first** in `HIDE_ORDER`: `["shot","rec","pin",...]`.
- Modify: `web/src/tiles/Tile.tsx`:
  - Add the candidates for the grid and popout views. They go before `"satellite"` in header order.
  - Add the buttons (`data-hb="shot"` and `data-hb="rec"`, class `chip`) before the satellite button.
  - Show the same two buttons in the full-screen header.
  - Add `menuItems` cases "Screenshot" and "Record", or "Stop recording" while recording.
  - Call `onSessionGone(sid)` when the session ends or the tile unmounts.
- Modify: `web/src/tiles/Tile.css`. Add a red pulsing dot for `.rec-chip[data-recording]`, and respect reduced motion.
- Create: `web/src/tiles/CaptureIcons.tsx`. `CameraIcon` and `RecordIcon`, as SVGs in the style of `DishIcon`.
- Test: `web/src/tiles/headerFit.test.ts`

**Rules:**
- Both buttons are disabled when the session isn't `live`.
- Record is also disabled when `recordingSid()` is another sid. Its tooltip is then "Recording in another session".
- Record is disabled with an ffmpeg-missing tooltip when `capture_status().ffmpeg` is false. Fetch that once per app load.
- While this sid is recording, the record button has `data-recording`, `aria-pressed=true`, and the tooltip "Stop recording". Clicking it calls `toggleRecording`.

- [x] **Step 1:** Write a failing test, `HIDE_ORDER starts with shot, rec`. Also `hiddenButtons hides shot first when one button must go`.
- [x] **Step 2:** Run `npm test -- headerFit`. Expected: FAIL.
- [x] **Step 3:** Implement it.
- [ ] **Step 4:** Run `npm test` and `npm run build`. Expected: both pass. Run the app with `Gyrus.bat` and check:
  - Both buttons show.
  - On a narrow tile they fold into ⋯ first.
  - A screenshot types its path, quoted where needed, with no Enter.
- [x] **Step 5:** Commit: `feat(capture): camera and record buttons on the session header`

### Task 7: Bundle ffmpeg, notices, version, acceptance

**Files:**
- Modify: `packaging/build.ps1`. Add a step before PyInstaller that downloads the pinned BtbN `ffmpeg-n*-win64-lgpl` zip into `build\ffmpeg\`. Check the pinned SHA-256 and throw on a mismatch. Extract `bin\ffmpeg.exe` and `LICENSE.txt`, and skip the download if they're already present and verified.
- Modify: `packaging/gyrus.spec`. Add `(build/ffmpeg/ffmpeg.exe, "ffmpeg")` to the app `binaries`, so the bundle's `_internal\ffmpeg\ffmpeg.exe` matches `find_ffmpeg`. If PyInstaller places it elsewhere, fix `find_ffmpeg` to use `_data_root()`.
- Modify: `packaging/notices.py`. Add `ffmpeg_entry(license_file: Path) -> Entry` (name "FFmpeg <version>", license "LGPL-2.1-or-later", the text from the extracted `LICENSE.txt`) to `collect()`. Regenerate `THIRD-PARTY-NOTICES.txt`.
- Test: `tests/test_notices.py`, `ffmpeg_entry` test.
- Modify: the version files (Global constraints) and `packaging/BUILD.md` per the usual release routine.
- Modify: tick this plan's boxes.

- [x] **Step 1:** Write a failing test, `test_ffmpeg_entry_reads_license`, then implement and run `pytest tests/test_notices.py -v`. Expected: PASS.
- [x] **Step 2:** Run `powershell -ExecutionPolicy Bypass -File packaging\build.ps1`. Expected: the installer builds, and `dist\Gyrus\_internal\ffmpeg\ffmpeg.exe` exists.
- [ ] **Step 3:** Run the acceptance checks on the **installed** build, with no ffmpeg on PATH:
  - A screenshot on a secondary monitor with different scaling is exact, and the path is in the prompt but not sent.
  - Record 10 s, then Stop: it plays in Media Player.
  - Send "what happens in this video?". Claude describes the content.
  - Esc and a plain click both cancel: no file and no typing.
  - The 2-minute cap stops the recording and the path is still typed.
  - Recording a full monitor: the bar is placed correctly.
  - Closing the session mid-recording: no file is left and nothing is typed.
- [x] **Step 4:** Run the full test suites (`pytest -q`, `npm test`). Commit: `vX.Y.Z: screenshot and screen recording straight into a session`.
