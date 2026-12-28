import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type W = Pick<Window, "__gyrusCaptured" | "__gyrusCaptureError" | "__gyrusRecording"> & { pywebview?: unknown };
let w: W;

describe("capture", () => {
  let capture: typeof import("./capture");
  let fileDrop: typeof import("./fileDrop");
  let toasts: typeof import("./ui/toastStore");

  beforeEach(async () => {
    vi.resetModules();
    w = {} as W; // the suite runs under node: a bare object stands in for the page
    vi.stubGlobal("window", w);
    fileDrop = await import("./fileDrop");
    toasts = await import("./ui/toastStore");
    capture = await import("./capture");
  });
  afterEach(() => { vi.unstubAllGlobals(); });

  const lastToast = () => { let t: string | null = null; toasts.subscribeToast((s) => { t = s?.text ?? null; })(); return t; };

  it("types the captured path into the registered terminal", () => {
    const insert = vi.fn();
    fileDrop.registerInsert("s1", insert);
    w.__gyrusCaptured!("s1", "C:\\a b\\x.png");
    expect(insert).toHaveBeenCalledWith('"C:\\a b\\x.png" ');
  });

  it("__gyrusCaptured with no terminal toasts the path", () => {
    w.__gyrusCaptured!("gone", "C:\\x.png");
    expect(lastToast()).toBe("Capture saved: C:\\x.png");
  });

  it("__gyrusCaptureError toasts the message", () => {
    w.__gyrusCaptureError!("s1", "Recording needs ffmpeg");
    expect(lastToast()).toBe("Recording needs ffmpeg");
  });

  it("recording store notifies subscribers on __gyrusRecording", () => {
    const seen: Array<string | null> = [];
    const off = capture.subscribeRecording((s) => seen.push(s));
    w.__gyrusRecording!("s1");
    expect(capture.recordingSid()).toBe("s1");
    w.__gyrusRecording!(null);
    expect(capture.recordingSid()).toBeNull();
    off();
    w.__gyrusRecording!("s2");
    expect(seen).toEqual(["s1", null]);
  });

  it("does nothing without pywebview", async () => {
    expect(() => { capture.takeScreenshot("s1"); capture.toggleRecording("s1"); capture.onSessionGone("s1"); }).not.toThrow();
    expect(await capture.ffmpegAvailable()).toBe(false);
  });

  it("toggleRecording starts, then stops when that session is recording", () => {
    const api = { start_recording: vi.fn().mockResolvedValue({ ok: true }), stop_recording: vi.fn().mockResolvedValue(null) };
    w.pywebview = { api };
    capture.toggleRecording("s1");
    expect(api.start_recording).toHaveBeenCalledWith("s1");
    w.__gyrusRecording!("s1");
    capture.toggleRecording("s1");
    expect(api.stop_recording).toHaveBeenCalled();
    capture.toggleRecording("s2");
    expect(api.start_recording).toHaveBeenCalledWith("s2");
  });

  it("takeScreenshot calls capture_screenshot", () => {
    const api = { capture_screenshot: vi.fn().mockResolvedValue(null) };
    w.pywebview = { api };
    capture.takeScreenshot("s1");
    expect(api.capture_screenshot).toHaveBeenCalledWith("s1");
  });

  it("toggleRecording ignores clicks while that session's start is pending", () => {
    const api = { start_recording: vi.fn().mockResolvedValue({ ok: true }), stop_recording: vi.fn() };
    w.pywebview = { api };
    capture.toggleRecording("s1");
    capture.toggleRecording("s1");
    expect(api.start_recording).toHaveBeenCalledTimes(1);
    expect(api.stop_recording).not.toHaveBeenCalled();
    w.__gyrusRecording!("s1"); // answered: recording
    capture.toggleRecording("s1");
    expect(api.stop_recording).toHaveBeenCalledTimes(1);
  });

  it("a pending start ends on an error, a cancelled pick (null) or a session close", () => {
    const api = { start_recording: vi.fn().mockResolvedValue({ ok: true }), cancel_recording: vi.fn().mockResolvedValue(null) };
    w.pywebview = { api };
    capture.toggleRecording("s1");
    w.__gyrusCaptureError!("s1", "Recording failed");
    capture.toggleRecording("s1");
    expect(api.start_recording).toHaveBeenCalledTimes(2);
    w.__gyrusRecording!(null);
    capture.toggleRecording("s1");
    expect(api.start_recording).toHaveBeenCalledTimes(3);
    capture.onSessionGone("s1");
    capture.toggleRecording("s1");
    expect(api.start_recording).toHaveBeenCalledTimes(4);
  });

  it("onSessionGone always cancels (a pick in progress is not the recording yet)", () => {
    const api = { cancel_recording: vi.fn().mockResolvedValue(null) };
    w.pywebview = { api };
    capture.onSessionGone("s1");
    expect(api.cancel_recording).toHaveBeenCalledWith("s1");
  });

  it("ffmpegAvailable asks once, caches, and seeds the recording state", async () => {
    const capture_status = vi.fn().mockResolvedValue({ ffmpeg: true, recording: "s9" });
    w.pywebview = { api: { capture_status } };
    expect(await capture.ffmpegAvailable()).toBe(true);
    expect(await capture.ffmpegAvailable()).toBe(true);
    expect(capture_status).toHaveBeenCalledTimes(1);
    expect(capture.recordingSid()).toBe("s9");
  });

  it("ffmpegAvailable without the api is false and not cached; a later call with the api asks for real", async () => {
    expect(await capture.ffmpegAvailable()).toBe(false);
    const capture_status = vi.fn().mockResolvedValue({ ffmpeg: true });
    w.pywebview = { api: { capture_status } };
    expect(await capture.ffmpegAvailable()).toBe(true);
    expect(capture_status).toHaveBeenCalledTimes(1);
  });

  it("ffmpegAvailable is false when the call throws", async () => {
    w.pywebview = { api: { capture_status: vi.fn().mockRejectedValue(new Error("x")) } };
    expect(await capture.ffmpegAvailable()).toBe(false);
  });
});
