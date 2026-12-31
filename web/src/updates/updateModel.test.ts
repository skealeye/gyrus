import { describe, expect, it, vi } from "vitest";
import {
  announceUpdate, checkLine, createNote, installUpdate, noteVersion, onUpdateFound, updatesView, whenApiReady,
  type UpdateApi, type UpdateInfo,
} from "./updateModel";

const avail = (version: string, dismissed = false): UpdateInfo => ({ status: "available", version, dismissed });

describe("update note", () => {
  it("note shows, Later hides until next version", async () => {
    const results: UpdateInfo[] = [avail("1.2.0"), avail("1.2.0", true), avail("1.3.0")];
    const dismiss = vi.fn(async () => {});
    const note = createNote({ check_update: async () => results.shift()!, dismiss_update: dismiss });
    expect(note.version()).toBeNull();
    await note.check();
    expect(note.version()).toBe("1.2.0");
    note.later();
    expect(note.version()).toBeNull();
    expect(dismiss).toHaveBeenCalledWith("1.2.0");
    await note.check(); // the same version again: still hidden
    expect(note.version()).toBeNull();
    await note.check(); // a newer one: shown again
    expect(note.version()).toBe("1.3.0");
  });

  it("nothing shows when there is no update, it was dismissed, or the check failed", async () => {
    expect(noteVersion({ status: "current" }, null)).toBeNull();
    expect(noteVersion({ status: "silent" }, null)).toBeNull();
    expect(noteVersion(avail("1.2.0", true), null)).toBeNull();
    const note = createNote({ check_update: async () => { throw new Error("x"); } });
    await note.check();
    expect(note.version()).toBeNull();
  });

  it("Check now reports each outcome in plain words", () => {
    expect(checkLine({ status: "current" })).toBe("You're up to date");
    expect(checkLine({ status: "error" })).toBe("Couldn't check for updates");
    expect(checkLine(avail("1.2.0"))).toBe("Gyrus 1.2.0 is available");
    expect(checkLine(null)).toBe("");
  });
});

describe("waiting for the desktop api", () => {
  it("runs at once when the api is already there", () => {
    const target = new EventTarget();
    const run = vi.fn();
    const api: UpdateApi = { check_update: async () => ({ status: "current" }) };
    whenApiReady(() => api, run, target);
    expect(run).toHaveBeenCalledTimes(1);
    target.dispatchEvent(new Event("pywebviewready"));
    expect(run).toHaveBeenCalledTimes(1);
  });

  it("waits for pywebviewready when the api arrives after mount", async () => {
    const target = new EventTarget();
    let api: UpdateApi | undefined;
    const check = vi.fn(async (): Promise<UpdateInfo> => avail("1.2.0"));
    const note = createNote(() => api); // made at mount, before pywebview fills its api
    const seen: (string | null)[] = [];
    whenApiReady(() => api, () => { void note.check(false).then(() => seen.push(note.version())); }, target);
    expect(check).not.toHaveBeenCalled();
    api = { check_update: check };
    target.dispatchEvent(new Event("pywebviewready"));
    await vi.waitFor(() => expect(seen).toEqual(["1.2.0"]));
    expect(check).toHaveBeenCalledWith(false);
  });

  it("does nothing after cleanup", () => {
    const target = new EventTarget();
    let api: UpdateApi | undefined;
    const run = vi.fn();
    const stop = whenApiReady(() => api, run, target);
    stop();
    api = {};
    target.dispatchEvent(new Event("pywebviewready"));
    expect(run).not.toHaveBeenCalled();
  });
});

describe("Settings › Updates", () => {
  it("offers Update to X when a check finds one, even a version the note was told Later about", () => {
    for (const info of [avail("1.2.0"), avail("1.2.0", true)]) {
      expect(updatesView({ phase: "idle", info })).toEqual({
        line: "Gyrus 1.2.0 is available", button: "Update to 1.2.0", checkDisabled: false, installDisabled: false });
    }
  });

  it("has no button while checking, when up to date, or when the check failed", () => {
    expect(updatesView({ phase: "checking", info: null })).toEqual({ line: "", button: null, checkDisabled: true, installDisabled: true });
    expect(updatesView({ phase: "idle", info: { status: "current" } }).button).toBeNull();
    const failed = updatesView({ phase: "idle", info: { status: "error" } });
    expect(failed.button).toBeNull();
    expect(failed.line).toBe("Couldn't check for updates");
  });

  it("is busy while downloading and checking, then says what happens next", () => {
    expect(updatesView({ phase: "installing", info: avail("1.2.0") })).toEqual({
      line: "Downloading and checking…", button: "Update to 1.2.0", checkDisabled: true, installDisabled: true });
    expect(updatesView({ phase: "idle", info: avail("1.2.0"), result: { ok: true } }).line)
      .toBe("Gyrus closes, installs 1.2.0 and opens again");
  });

  it("shows a failure and lets the user try again", () => {
    const v = updatesView({ phase: "idle", info: avail("1.2.0"), result: { ok: false, message: "The download didn't check out" } });
    expect(v).toEqual({ line: "The download didn't check out", button: "Update to 1.2.0", checkDisabled: false, installDisabled: false });
    expect(updatesView({ phase: "idle", info: avail("1.2.0"), result: { ok: false } }).line).toBe("The update didn't start");
  });

  it("installUpdate always settles to a result", async () => {
    expect(await installUpdate(() => ({ install_update: async () => ({ ok: true }) }))).toEqual({ ok: true });
    expect(await installUpdate(() => ({ install_update: async () => { throw new Error("x"); } }))).toEqual({ ok: false, message: "The update didn't start" });
    expect(await installUpdate(() => undefined)).toEqual({ ok: false, message: "The update didn't start" });
  });

  it("a manual check that finds one brings up the title-bar note, even after Later", async () => {
    const note = createNote({ check_update: async () => avail("1.2.0"), dismiss_update: async () => {} });
    await note.check();
    note.later();
    expect(note.version()).toBeNull();
    const seen: string[] = [];
    const stop = onUpdateFound((info) => { note.offer(info); seen.push(note.version() ?? "none"); });
    announceUpdate({ status: "current" }); // nothing new: not announced
    announceUpdate(avail("1.2.0", true));
    stop();
    announceUpdate(avail("1.3.0"));
    expect(seen).toEqual(["1.2.0"]);
  });
});
