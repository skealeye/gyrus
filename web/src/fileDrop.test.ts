import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { deliverPaths, forwardDrop, insertPaths, quotePaths, registerInsert, SINK_ID, startDrop } from "./fileDrop";

describe("insertPaths", () => {
  it("quotes a path with spaces", () => {
    const insert = vi.fn();
    registerInsert("s1", insert);
    expect(insertPaths("s1", ["C:\\a b\\x.png"])).toBe(true);
    expect(insert).toHaveBeenCalledWith('"C:\\a b\\x.png" ');
  });

  it("returns false for an unknown sid", () => {
    expect(insertPaths("nope", ["C:\\x.png"])).toBe(false);
  });

  it("unregister removes it", () => {
    const insert = vi.fn();
    const off = registerInsert("s2", insert);
    off();
    expect(insertPaths("s2", ["C:\\x.png"])).toBe(false);
    expect(insert).not.toHaveBeenCalled();
  });

  it("a stale unregister does not remove a newer registration", () => {
    const off = registerInsert("s3", vi.fn());
    const insert = vi.fn();
    registerInsert("s3", insert);
    off();
    expect(insertPaths("s3", ["C:\\x.png"])).toBe(true);
    expect(insert).toHaveBeenCalled();
  });
});

describe("fileDrop", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("quotes only paths with spaces and ends with a space", () => {
    expect(quotePaths(["C:/a/b.png", "C:/my files/c.png"])).toBe('C:/a/b.png "C:/my files/c.png" ');
  });

  it("types the real paths Python reports and skips the fallback", async () => {
    const insert = vi.fn();
    const save = vi.fn();
    startDrop([new File(["x"], "b.png")], insert, save);
    deliverPaths(["C:/a/b.png"]);
    await vi.advanceTimersByTimeAsync(1000);
    expect(insert).toHaveBeenCalledWith("C:/a/b.png ");
    expect(save).not.toHaveBeenCalled();
  });

  it("saves the bytes and types that path when Python reports nothing", async () => {
    vi.useRealTimers();
    const insert = vi.fn();
    const save = vi.fn().mockResolvedValue("C:/tmp/b.png");
    startDrop([new File(["x"], "b.png")], insert, save);
    await vi.waitFor(() => expect(insert).toHaveBeenCalledWith("C:/tmp/b.png "));
    expect(save).toHaveBeenCalledWith("b.png", "eA==");
  });

  it("saves the bytes at once when Python answers with no paths", async () => {
    const insert = vi.fn();
    const save = vi.fn().mockResolvedValue("C:/tmp/b.png");
    startDrop([new File(["x"], "b.png")], insert, save);
    deliverPaths([]);
    await vi.advanceTimersByTimeAsync(0); // no 400 ms wait
    expect(insert).toHaveBeenCalledWith("C:/tmp/b.png ");
    await vi.advanceTimersByTimeAsync(1000);
    expect(save).toHaveBeenCalledTimes(1); // the fallback timer was cancelled
  });

  it("ignores paths when no drop is waiting", () => {
    expect(() => deliverPaths(["C:/x"])).not.toThrow();
  });
});

describe("forwardDrop", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("re-dispatches just the files to the sink element, not the document", () => {
    const dispatched: { type: string; files: File[] }[] = [];
    const sink = { dispatchEvent: (e: { type: string; dataTransfer: { files: File[] } }) => { dispatched.push({ type: e.type, files: e.dataTransfer.files }); return true; } };
    vi.stubGlobal("document", { getElementById: (id: string) => (id === SINK_ID ? sink : null) });
    vi.stubGlobal("DataTransfer", class { files: File[] = []; items = { add: (f: File) => this.files.push(f) }; });
    vi.stubGlobal("DragEvent", class { type: string; constructor(type: string, init: { dataTransfer: unknown }) { this.type = type; Object.assign(this, init); } });
    const files = [new File(["x"], "a.png"), new File(["y"], "b c.txt")];
    expect(forwardDrop(files)).toBe(true);
    expect(dispatched).toEqual([{ type: "drop", files }]);
    expect(dispatched[0].files[0]).toBe(files[0]); // the same File objects (WebView2 maps them to paths)
  });

  it("returns false without a sink (no pywebview): the fallback timer handles it", () => {
    vi.stubGlobal("document", { getElementById: () => null });
    expect(forwardDrop([new File(["x"], "a.png")])).toBe(false);
  });
});
