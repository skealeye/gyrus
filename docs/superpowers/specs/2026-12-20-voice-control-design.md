# Voice control for Gyrus: feasibility and design

**Status:** proposal, not started. Written 2026-12-20 from a read of v1.0.36.

**Goal:** Talk to several Claude Code sessions at once from the Gyrus window. You say which session a request is for and Gyrus types it there. When a session finishes or needs you, Gyrus says so out loud in a sentence or two, one session at a time.

## Verdict: feasible, and most of the plumbing exists

Gyrus already does the three hard parts. Voice is a layer on top of them, not a rewrite.

| Need | Already in Gyrus |
|---|---|
| Send text to a specific session | `Hub._write(sid, data)` writes to that session's pty. `_submit` shows how a typed command gets its Enter. |
| Know when a session is done or blocked | Hook statuses: `working`, `permission`, `idle`, `your_turn`. `Hub._apply` sees every transition (`server/hub.py` ~1137). |
| Know what a session said | `transcript.py` → `Exchange.last` (the turn's last text block). Catch up already uses it. |
| Address sessions by name | Each session record has a `name` and `cwd` (`sessions.py`). |

The Claude app's voice mode cannot be embedded, as far as we know, so Gyrus needs its own pipeline: speech-to-text, a router, and text-to-speech. Check for a new official voice API before starting.

## Architecture

```
mic (web UI, push-to-talk)
  → STT (local faster-whisper on the GPU)
  → router (name match, Haiku fallback) → target sid + prompt text
  → Hub: type the prompt into that session's pty, then Enter
...
Hub status transition (working → idle/your_turn, or → permission)
  → read Exchange.last → short spoken summary (Haiku)
  → announcement queue (one at a time) → TTS (local Kokoro or Piper) → speaker
```

- **Capture:** push-to-talk (hotkey plus a button in the top bar) to start. Always-listening with a wake word ("Gyrus, …") comes later. WebView2 `getUserMedia` needs mic permission handled in pywebview. If that's awkward, record natively in Python (`sounddevice`) instead.
- **STT:** `faster-whisper` locally (`small.en` or `medium.en` on CUDA). Fast, free, private. Load it lazily so startup stays quick. Optional cloud fallback for machines without a GPU.
- **Routing:**
  1. An explicit name wins: "tell Billing …", "Inbox: …". Fuzzy match against session names and folder names.
  2. No name: the focused tile.
  3. Ambiguous: ask out loud ("Billing or BillingApi?") and don't send.
  - Optional: a Haiku call to split one utterance into several targets ("tell Inbox X and Gyrus Y").
- **Injection:** reuse the hub's draft and submit path so a voice prompt never lands on top of a half-typed draft. If the draft isn't empty, hold the prompt and say so.
- **Announcements:** on `working → idle/your_turn`, summarize `Exchange.last` to ≤ 2 sentences ("Inbox's done: the label test passes."). On `→ permission`: "Billing needs approval." The queue is FIFO, one voice at a time, and drops stale items when the user has already focused that tile.
- **TTS:** local Kokoro or Piper. Cache the voice model; stream audio so speech starts fast.

## Safety rules

- **No voice approvals in v1.** Permission prompts are announced, but answered on screen. A misheard "yes" must never approve a tool call.
- Never send to a session whose name match is below the confidence threshold. Ask instead.
- A visible "heard: … → sending to X" toast for 3 s with an Undo (Esc) before Enter is pressed.
- Mute toggle for announcements, and a "speak only for the focused session" option.

## Plan

### Phase 1: one-way voice (talk → session)
- [ ] Push-to-talk capture and the STT service, lazy-loaded. *Check:* a 5 s utterance is transcribed in under 1.5 s on a desktop NVIDIA GPU.
- [ ] Router with name and fuzzy matching plus a focused-tile fallback. *Check:* unit tests for exact, fuzzy, ambiguous and no-match cases.
- [ ] Inject through the draft and submit path, with the "heard → target" toast and Undo. *Check:* a non-empty draft is never overwritten; Esc within 3 s cancels.

### Phase 2: talk back (session → you)
- [ ] Hook-transition listener feeding an announcement queue. *Check:* two sessions finishing together are spoken one after the other, never overlapping.
- [ ] Summarizer (Haiku) of `Exchange.last` to ≤ 2 sentences, with a plain truncation fallback offline. *Check:* a long answer becomes one short spoken line.
- [ ] Local TTS playback, plus mute and focused-only settings. *Check:* the mute setting is remembered across restarts.

### Phase 3: nice to have
- [ ] Wake word / always listening.
- [ ] "What's everyone doing?" → a spoken roll call of each session's state.
- [ ] One utterance sent to several sessions.
- [ ] Voice approvals behind an explicit confirm phrase, only if Phase 1–2 prove reliable.

## Open questions

- Is a new Python dependency OK (`faster-whisper`, `sounddevice`, a TTS package), or should STT/TTS run as a separate sidecar process to keep the installer lean?
- Bundle size: whisper and TTS models add hundreds of MB. Download them on first use instead?
- Which voice and speaking speed, and whether each session gets its own voice so you can tell them apart by ear.
- API key handling for the Haiku router and summarizer (`.env`, never committed).

## Research findings (2026-12-20)

**How measured:** on this machine (a desktop NVIDIA GPU with 24 GB (about 40% already in use by other apps), a 16-core desktop CPU, Python 3.14.3), in a throwaway venv under `%TEMP%\voice-research`, deleted afterwards (it reached 5.4 GB). The STT test clip is a 6.1 s, 16 kHz mono WAV made with Windows SAPI: "Tell Billing to rerun the price history import, then open a pull request with the fix." Times are in-process `time.perf_counter()` wall clock. Each figure is one cold run, then the best of two warm runs.

### 1. Official route: nothing a host app can use

| Surface | What it does | Usable from Gyrus? |
|---|---|---|
| CLI `/voice` | Dictation only. Audio streams to Anthropic's STT, so it needs a claude.ai login. It is free (no tokens) and tuned for code words, with the project and branch names as hints. Hold or tap; tap mode sends at 3+ words. No speech back. | Yes, already, but only in the tile that has focus. It can't route or announce. |
| Desktop app Code tab and claude.ai/code: **Talk to Claude** | Two-way voice call, public beta on Pro/Max/Ultra/Team. "Claude answers out loud and passes your requests to the session." Permission prompts are answered on screen. | No. The docs and changelog name only desktop and web sessions. Nothing mentions the CLI, Remote Control, the Agent SDK or `-p`. |
| Claude API (platform docs) | No audio input or output, no realtime endpoint. Searching "voice audio realtime speech" finds nothing relevant. | No. |

Sources: [changelog entry](https://claude.com/changelog/voice-conversations-in-claude-code), [desktop: Talk to Claude in a voice call](https://code.claude.com/docs/en/desktop#talk-to-claude-in-a-voice-call), [voice dictation](https://code.claude.com/docs/en/voice-dictation), [platform docs](https://platform.claude.com/docs).

**Recommendation:** build Gyrus's own pipeline. Check again when Talk to Claude leaves beta. `/voice` stays the free fallback for the focused tile.

### 2. Announcement source: use the Stop hook, which is already wired in

- **Schema ([hooks reference](https://code.claude.com/docs/en/hooks)):**
  - `Stop` carries `last_assistant_message` (the text of Claude's final response), plus `stop_hook_active`, `background_tasks` and `session_crons`.
  - `SubagentStop` adds `agent_id`, `agent_type`, `agent_transcript_path` and the subagent's own `last_assistant_message`.
  - `Notification` carries `message` and `notification_type`: `permission_prompt`, `idle_prompt`, `agent_needs_input` and others. `permission_prompt` fires only after the prompt has waited about 6 s.
  - The docs say to use `last_assistant_message` instead of reading the transcript, because the transcript is written asynchronously and can lag.
- **Gyrus already receives all of it:**
  - `bridge/settings.py` registers Stop, Notification and SubagentStart/Stop through each session's `--settings` file.
  - The bridge appends each hook to `spool.jsonl`.
  - `Hub._poll_spool` → `_on_record` (`server/hub.py` ~1182) gets the full hook dict.
  - `status.on_hook` already stores `last_assistant_message` as the tile message, but cut to 300 characters (`MAX_MESSAGE`).
- **Simpler than `Exchange.last`?** Yes. It needs no file read and no debounce. `Exchange.last` needs the summary timers and the late re-read precisely because the transcript lags.

**Recommendation:**
- Announce from `_on_record`, using the full `data["last_assistant_message"]` on `Stop` and `notification_type == "permission_prompt"` for "needs approval".
- Skip `SubagentStop` (too chatty).
- Interrupts fire no Stop (the hub's `on_interrupt`), so they are silent, which is the right behaviour.

### 3. STT: faster-whisper large-v3-turbo on CUDA

faster-whisper 1.2.1 with ctranslate2 4.9.4 on the 6.1 s clip:

| Model | Device | Load | 1st call | Warm (beam 1) | Warm (beam 5) | Download |
|---|---|---|---|---|---|---|
| small.en | CUDA fp16 | 1.45 s | 1.60 s | 1.02 s | 1.4–1.9 s | 461 MB |
| **large-v3-turbo** | CUDA fp16 | 2.96 s | 1.08 s | **0.54 s** | 0.66 s | 1,543 MB |
| small.en | CPU int8 (16 cores) | 1.58 s | 1.78 s | 1.72 s | 2.2 s | 461 MB |
| large-v3-turbo | CPU int8 | 3.99 s | 7.8 s | 7.1 s | 7.4 s | 1,543 MB |
| Claude `/voice` | Anthropic cloud | none | streams live as you speak | n/a | n/a | 0 |

- **Accuracy:** both models wrote "Tell Billing to *rear on*…" (the clip is a robotic SAPI voice, so real speech should do better). Pass the session names as `hotwords`/`initial_prompt`, and fuzzy-match "Billing" to "Billing". `/voice` could not be measured here (it needs a live mic in an interactive CLI), and it can't feed a router anyway: it types into its own CLI.
- **CUDA weight:** ctranslate2 4.9.4 needs only `cublas64_12.dll` (98 MB) and `cublasLt64_12.dll` (638 MB) from `nvidia-cublas-cu12`. That is 736 MB, or 549 MB zipped.
  - cuDNN is not needed. Checked with `GetModuleHandle` after a CUDA transcription: none of the `cudnn_*64_9.dll` libraries load, and ctranslate2 ships its own 0.3 MB `cudnn64_9.dll` stub. cudart is linked statically.
  - Without the cublas DLLs: `RuntimeError: Library cublas64_12.dll is not found`.
  - The cudnn wheel (1 GB) can be dropped.
- **Gotchas:**
  - faster-whisper imports PyAV (78 MB) and onnxruntime (52 MB, for Silero VAD).
  - PyAV 19.1 breaks faster-whisper's file decoding (`open() got an unexpected keyword argument 'metadata_errors'`). Passing a 16 kHz float32 numpy array, which is what mic capture produces, avoids it.

**Recommendation:**
- Use large-v3-turbo on CUDA. On a desktop NVIDIA GPU it is both faster and stronger than small.en (0.54 s warm for 6 s of speech).
- Fall back to small.en int8 on the CPU (1.7 s) when there is no NVIDIA GPU.
- Load the model when voice is switched on, not when the app starts.

### 4. TTS: Kokoro int8 on the CPU, sentence by sentence; SAPI as fallback

Test line: "Inbox is done. The label test passes and the README is updated." (about 4 s of audio).

| Engine | Load | Time to first audio (warm) | Size | Licence | Quality (from docs and samples) |
|---|---|---|---|---|---|
| Windows SAPI, David/Zira Desktop | none | 11–59 ms (whole line) | built in | OS | Robotic, 2000s-era. Narrator's natural voices aren't offered to third-party apps (WinRT here lists only David, Zira and Mark). The unofficial [NaturalVoiceSAPIAdapter](https://github.com/gexgd0419/NaturalVoiceSAPIAdapter) says it may break at any update. |
| Piper 1.9.2, `en_US-lessac-medium` | 0.61 s | 0.04 s first chunk, 0.12 s whole line | 60 MB voice + 48 MB package (bundles espeak-ng) | GPL-3.0 (piper1-gpl). Voice licences vary: lessac uses the Blizzard 2013 dataset licence. | Clear and fast, but flatter. |
| **Kokoro v1.0** (kokoro-onnx 0.4.7, CPU onnxruntime) | 0.74–0.93 s | 1.14 s (fp32) / 1.21 s (int8) for the whole line; **0.52 s** for one sentence ("Inbox is done.") | 88 MB int8 (310 MB fp32) + 27 MB voices + 18 MB espeak-ng | Weights Apache-2.0, kokoro-onnx MIT. Phonemizing uses phonemizer-fork and espeak-ng, both GPL-3.0. | Usually rated near the top of open TTS. 82M parameters, about 50 voices, enough for one voice per session. |

- `create_stream` doesn't help with short lines: the two-sentence line comes back as a single chunk. Split the text by sentence in Gyrus instead, and play sentence 1 while sentence 2 renders.
- Kokoro on the GPU (onnxruntime-gpu) would need cuDNN (+1 GB), which isn't worth it at these lengths.
- GPL note: both local voices pull in GPL code (espeak-ng). That's fine for a private build. Check it before distributing.

**Recommendation:** use Kokoro int8 on the CPU, sentence by sentence (about 0.5 s to first audio), with SAPI until the model has downloaded. Kokoro's voice set answers the "own voice per session" question.

### 5. Mic capture: `sounddevice` in Python

- **WebView2 `getUserMedia`:**
  - pywebview 6.2.1 (repo `.venv`) never subscribes to `CoreWebView2.PermissionRequested` in `platforms/edgechromium.py`, so WebView2 shows its own permission prompt.
  - The page is served by pywebview's `http_server` on `http://127.0.0.1:<random port>` (`http.py` `_get_random_port`, unless `http_port` is passed). That is a secure context, but the origin changes every run, so a remembered "Allow" probably won't carry over.
  - The fix is about 20 lines: in a `loaded` handler (like `watch_drops`), add a handler to `window.native.webview.CoreWebView2.PermissionRequested` that allows `Microphone`. That code is untested.
  - The audio then still has to travel from the page to Python (about 64 KB/s over the hub websocket).
- **`sounddevice` 0.5.6 (MIT):**
  - PortAudio x64 DLL: 300 KB (the wheel ships 6 variants, 1.9 MB). It needs numpy, which STT needs anyway.
  - It records straight into the process that runs STT, with no WebView2 prompt. The Windows mic privacy setting for desktop apps applies to both routes.
- **Push-to-talk:**
  - Gyrus has no global hotkey today. Its shortcuts are page `keydown` handlers (`App.tsx`).
  - PTT keydown/keyup (and a top-bar button) can send start/stop to the hub, which tells the recorder. It works while Gyrus has focus, the same as every other Gyrus shortcut.
  - A global PTT later needs a low-level keyboard hook (`RegisterHotKey` gets no key-up).
- The bundled ffmpeg can also record the mic (dshow), but it needs device names and a process start per utterance. Not recommended.

**Recommendation:** `sounddevice`, in the same process as STT.

### 6. Packaging and the Haiku key

| Option | Installer (56 MB today) | First-use download | Notes |
|---|---|---|---|
| A. In-app, GPU STT + Kokoro | +about 1 GB raw (cublas 736 + ctranslate2 67 + PyAV 78 + onnxruntime 52 + numpy 52 + espeak 18 + tokenizers 8 MB), about 650 MB compressed | models 1.5 GB + 115 MB | Every app update ships it. VRAM is held inside the UI process. |
| B. In-app, CPU only (small.en int8 + Kokoro) | about +280 MB raw | models 461 MB + 115 MB | Slower STT (1.7 s). Still doubles-plus the bundle. |
| **C. Sidecar `gyrus-voice` process, fetched on first use** into `%LOCALAPPDATA%` | **unchanged** | about 650 MB runtime (GPU) or about 150 MB (CPU), plus models | Crash isolation. Exiting it frees VRAM. Updates independently. No CUDA DLLs in the main bundle. |

- Every package installed as Python 3.14 wheels: ctranslate2 4.9.4, onnxruntime 1.32, sounddevice 0.5.6, kokoro-onnx 0.4.7, piper-tts 1.9.2. The sidecar can share Gyrus's Python version.
- **Haiku without an API key:** `claude -p --model haiku` uses the user's Claude Code login and counts toward their plan.
  - Don't use `--bare`: it is faster, but it ignores the subscription login and needs `ANTHROPIC_API_KEY` ([headless docs](https://code.claude.com/docs/en/headless)).
  - Without `--bare`, the user's own hooks, MCP servers and CLAUDE.md load. Pass `--settings '{"disableAllHooks":true}' --strict-mcp-config`. Otherwise the hooks in `~/.claude/settings.json` fire on every summary.
- **Measured:** 3 runs from an empty `%TEMP%` folder, `--output-format json`, model resolved to `claude-haiku-5-5`.
  - Wall time: **8.5 s, 4.6 s, 7.2 s**. Of that, API time was 1.5–2.0 s; the rest is process start-up.
  - The client-side cost estimate was $0.0004–0.003 per call (on a subscription this counts toward plan limits).
  - The answer was one sentence but about 40 words, so the prompt needs a hard limit ("≤ 15 words, to be spoken").
- **Recommendation:**
  - No `.env` key and no LLM on the hot path.
  - Announce at once with a template ("Inbox's done.") plus the first sentence of `last_assistant_message`, with markdown and code stripped.
  - Make the Haiku summary an opt-in extra, best run as one long-lived `claude -p --input-format stream-json` worker to skip the start-up cost.
  - The Phase 1 router stays local (name and fuzzy match). A Haiku split of multi-target utterances moves to Phase 3.

### Revised Phase 1 (replaces the one above)

- [ ] Voice sidecar, installed on first use: `sounddevice` capture and faster-whisper large-v3-turbo on CUDA (only the cublas DLLs), with small.en int8 on the CPU as the fallback. *Check:* a 6 s utterance is transcribed in under 1 s warm on a desktop NVIDIA GPU; the Gyrus installer size doesn't change.
- [ ] Push-to-talk (page hotkey and top-bar button) → hub → sidecar start/stop, with session names passed as hotwords. *Check:* key release to text in under 1.5 s with a warm model.
- [ ] Router with name and fuzzy matching plus the focused-tile fallback (unchanged). *Check:* unit tests for exact, fuzzy ("Billing"), ambiguous and no-match.
- [ ] Inject through the draft and submit path, with the toast and Undo (unchanged). *Check:* a non-empty draft is never overwritten; Esc within 3 s cancels.

**Phase 2 changes:**
- Announcements come from the Stop hook's `last_assistant_message` in `_on_record`, not `Exchange.last`.
- TTS is Kokoro int8 in the sidecar, sentence by sentence, with SAPI as fallback.
- The Haiku summary becomes optional and runs through `claude -p` (no API key).
