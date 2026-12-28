# Screen capture to a session: design

**Status:** agreed with the user in conversation on 2026-11-16. Not built yet.

## 1. Why

- Today, showing Claude something on screen takes several steps: open Snipping Tool, clip, save, then drag the file onto the session.
- The user wants "a fast and direct way to 'show' Claude stuff": one click on the session, select an area, and the capture is already in that session.
- Video works the same way. The user has dropped video files into Claude Code before and it understood them. They want exactly that, minus the manual steps: "how it's doing it in the backend I don't care about".

## 2. Goals, non-goals and anti-goals

**Goals**
- Two buttons on every session's top bar: **camera** (screenshot) and **record** (video).
- One click, drag a box, and the file's path is typed into *that* session's prompt.
- The result is the same as dragging the file in by hand today.

**Non-goals**
- Annotating or editing a capture (arrows, blur, crop afterwards).
- Audio in recordings.
- Global hotkeys, or capture from outside Gyrus.
- Gyrus converting video for Claude (frames, GIFs and so on). Claude Code handles the file.
- Hiding or minimizing Gyrus during capture. **The user's call:** Gyrus stays as it is, and whatever is visible on screen, Gyrus included, can be captured.

**Anti-goals**
- Anything that adds steps compared to Snipping Tool plus drag and drop: extra dialogs, a "choose a screen" picker, a save-as prompt.
- Sending the prompt automatically. The user may want to add a note first.
- A capture landing in the wrong session.

## 3. Behavior

### Camera
1. Clicking it freezes the current screen image and shows it dimmed on every monitor, as an overlay.
2. The user drags a rectangle, which shows undimmed while dragging. Releasing the mouse captures that area. A plain click without a drag cancels, and so does Esc or right-click (my call).
3. The PNG is saved to the capture folder (§5). Its path is typed into the session's prompt the same way a dropped file's path is: quoted if it contains spaces, followed by a space, and **no Enter**.
4. The session's terminal gets focus, so the user can type a note straight away (my call).

### Record
1. Clicking it shows the same overlay, but over the *live* screen. The user drags a box, and recording starts when the mouse is released. Esc cancels before recording starts.
2. While recording:
   - The area has a thin outline drawn just outside it, so the outline is not in the video.
   - A small floating bar next to the area shows the elapsed time and a Stop button. The bar is also outside the area.
   - The record button on the session's top bar shows that it is recording, for example a red pulsing dot.
   - Clicking that button, or Stop on the floating bar, ends the recording.
3. The recording stops by itself at **2 minutes** (my call).
4. The MP4 is saved and its path is typed into the prompt, the same way as the camera (step 3 above).
5. Only one recording runs at a time across all of Gyrus. While one runs, the record buttons of the other sessions are disabled and show the tooltip "Recording in another session" (my call). Screenshots are still allowed.

### Errors
- If ffmpeg fails to start, or the recording fails, a short toast or the existing alert mechanism says so, and nothing is typed into the session.
- If the session closes during a recording, the recording stops and the file is discarded.

## 4. Approaches considered

1. **Gyrus draws its own selection overlay, captures in Python, and records with a bundled ffmpeg.** *Picked by the user.* It is truly one click for both photo and video, and the two behave the same way. The cost is a bigger installer (ffmpeg).
2. **Windows Snipping Tool** (`ms-screenclip:`), with the result taken from the clipboard. Least code for screenshots. Video would mean watching the Screen Recordings folder, which is fragile and depends on Windows versions.
3. **The browser's screen share inside the WebView** (`getDisplayMedia` plus MediaRecorder). No ffmpeg is needed, but every capture shows a "choose a screen" dialog first, which goes against the whole point.

The user chose 1, with ffmpeg **bundled** rather than relying on an installed copy.

## 5. Technical decisions

- **Where it lives:** in Python, on the desktop side. The overlay and the capture need native windows across all monitors, and the WebView can't draw outside its own window. The web UI calls the `desktop_api.py` js_api, for example `capture_screenshot()` and `start_recording()` / `stop_recording()`. Those calls return the file path, and the web UI types it with the same helper `fileDrop.ts` uses. This keeps "type a path into a session" in one place (my call).
- **Multi-monitor and DPI:** the overlay covers the whole virtual desktop, including monitors to the left of or above the primary one, which have negative coordinates. The selection must map to the correct physical pixels under per-monitor DPI scaling. This is the part most likely to go wrong; test it with mixed scaling.
- **Screenshot library:** the builder's choice, for example `mss`. It must be a runtime dependency that PyInstaller can bundle. Pillow is currently dev-only, so it would have to move to runtime dependencies if it's used.
- **Overlay technology:** the builder's choice, for example tkinter or a native Win32 window. It must be borderless and topmost, and must not steal the session or the Gyrus window permanently.
- **ffmpeg:** use a 64-bit Windows **LGPL** build. Record with `gdigrab`, using an offset and size, no cursor flag change (the cursor is included), around 30 fps. Encode with `h264_mf` (Windows Media Foundation H.264) into MP4 with `+faststart`. LGPL plus the built-in Windows encoder keeps licensing simple for a closed-source app. If `h264_mf` isn't available on a machine, fall back to `mpeg4` (my call). Stop it cleanly by sending `q` on stdin, so the MP4 is finalized.
- **Even sizes:** H.264 needs even width and height, so round the selection down to even numbers.
- **Packaging:**
  - Add `ffmpeg.exe` to `packaging/gyrus.spec` binaries.
  - Add a fetch step to `build.ps1`: download a pinned version and check its SHA-256.
  - Add the ffmpeg LGPL notice to `THIRD-PARTY-NOTICES.txt` through `packaging/notices.py`.
  - The installer grows by about 30–80 MB, which the user accepted.
- **Let Claude use the bundled ffmpeg (my call):** as far as we know, Claude Code reads a video by pulling frames out with ffmpeg from the shell, and ffmpeg is not on this PC's PATH. Without it, a recording might be useless to Claude. So every session Gyrus starts gets the bundled ffmpeg's folder **appended** to its PATH. An ffmpeg the user installed themselves still wins.
- **Typing the path:** today the drop handler isn't a shared helper; it's `quotePaths` plus `term.paste` inside `TerminalPane.tsx`. Pull it out into a small per-session "insert paths" call that both drop and capture use.
- **Finishing on its own:** the 2-minute stop and the floating Stop button both happen in Python. Python has to tell the page which session the finished file belongs to, for example with a js event carrying the session id and the path. The page then types the path into that session.
- **Floating bar placement:** the bar goes outside the area. If there's no room (the area fills a monitor), it goes on another monitor. On a single monitor it sits inside the area's top-right corner and shows up in the video, which is accepted (my call).
- **Dev runs:** if ffmpeg isn't bundled, use one found on PATH. If there is none, the record button shows a tooltip saying ffmpeg is missing (my call).
- **Capture folder:** `%TEMP%\gyrus-captures\`, with file names like `shot-YYYYMMDD-HHMMSS.png` and `rec-YYYYMMDD-HHMMSS.mp4`. Files older than 7 days are deleted when Gyrus starts (my call).
- **Top bar:**
  - The two buttons go in `web/src/tiles/Tile.tsx` next to the other header buttons, with icons in the existing icon style.
  - Add ids to `HIDE_ORDER` in `web/src/tiles/headerFit.ts`. They fold into the ⋯ menu before pin, minimize and the other core buttons, and the ⋯ menu gets "Screenshot" and "Record" items (my call).
  - Tooltips: "Screenshot to this session" and "Record screen to this session".
- **Version:** bump the app version, following the usual rule.

## 6. Left to the builder

- The exact overlay toolkit and screenshot library, within the constraints above.
- The icon artwork.
- The look of the floating recording bar, matching the current theme where practical.
- The ffmpeg version to pin. BtbN's LGPL builds are the likely source, since gyan.dev only publishes GPL builds.

## 7. Acceptance

- Camera, drag on a secondary monitor with different scaling: the PNG shows exactly the selected area, and the path appears in that session's prompt without being sent.
- Record 10 s, then Stop: the MP4 plays in Windows Media Player. Dropping the path into Claude works the same as a manually dropped video.
- Esc or a plain click cancels: nothing is saved and nothing is typed.
- The 2-minute limit stops the recording and the path is still typed.
- In the installed build (not only in dev), recording works with no ffmpeg on PATH.
- Send a 10 s recording to a session with a note like "what happens in this video?". Claude describes what's in it, not just that a file exists.
- Recording a full monitor works. The bar goes on another monitor, or on a single monitor it sits in the corner of the area.
