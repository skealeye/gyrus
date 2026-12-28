import { describe, expect, it, vi } from "vitest";
import { agoText, emptyText, firstLine, headerText, HistoryCache, markLooked, pillOf, seedLooked, segments, summaryVersion, whereText } from "./cards";
import type { Summary } from "./model";
import type { Exchange, SessionStatus } from "../net/hubClient";

const sum = (sid: string, activity: number, extra: Partial<Summary> = {}): Summary => ({
  sid, question: "q", answer: "a", at: activity, count: 1, activity, ...extra,
});
const st = (state: SessionStatus["state"], ended = false): SessionStatus => ({ state, since: 0, message: "", ended });

describe("seedLooked / markLooked", () => {
  it("seeds a session first seen with its activity, so nothing is NEW at launch", () => {
    const l = seedLooked({}, [sum("a", 100), sum("b", 50)]);
    expect(l).toEqual({ a: 100, b: 50 });
  });

  it("leaves sessions already seen alone (a later change stays NEW)", () => {
    const l0 = { a: 100 };
    const l = seedLooked(l0, [sum("a", 200), sum("c", 7)]);
    expect(l).toEqual({ a: 100, c: 7 });
  });

  it("returns the same object when nothing is new (no re-render)", () => {
    const l0 = { a: 100 };
    expect(seedLooked(l0, [sum("a", 300)])).toBe(l0);
  });

  it("markLooked only moves forward", () => {
    expect(markLooked({ a: 100 }, "a", 150)).toEqual({ a: 150 });
    const l0 = { a: 100 };
    expect(markLooked(l0, "a", 90)).toBe(l0);
    expect(markLooked({}, "b", 5)).toEqual({ b: 5 });
  });
});

describe("whereText", () => {
  it("says open with a 1-based slot, or minimized, never field/sideline", () => {
    expect(whereText(0)).toBe("open · slot 1");
    expect(whereText(2)).toBe("open · slot 3");
    expect(whereText(-1)).toBe("minimized");
  });
});

describe("agoText", () => {
  it("formats the time since the last activity", () => {
    expect(agoText(1000, 1000)).toBe("just now");
    expect(agoText(1059, 1000)).toBe("just now");
    expect(agoText(1000 + 5 * 60, 1000)).toBe("5 min ago");
    expect(agoText(1000 + 3 * 3600, 1000)).toBe("3 h ago");
    expect(agoText(1000 + 2 * 86400, 1000)).toBe("2 d ago");
    expect(agoText(1000, 0)).toBe(""); // no activity yet
  });
});

describe("pillOf", () => {
  it("maps statuses onto the three pills (plus ended)", () => {
    expect(pillOf(st("permission"))).toEqual({ kind: "waiting", label: "Needs you" });
    expect(pillOf(st("your_turn"))).toEqual({ kind: "waiting", label: "Needs you" });
    expect(pillOf(st("working"))).toEqual({ kind: "working", label: "Working" });
    expect(pillOf(st("starting"))).toEqual({ kind: "working", label: "Working" });
    expect(pillOf(st("idle"))).toEqual({ kind: "idle", label: "Idle" });
    expect(pillOf(undefined)).toEqual({ kind: "idle", label: "Idle" });
    expect(pillOf(st("permission", true))).toEqual({ kind: "ended", label: "Ended" });
  });
});

describe("headerText", () => {
  it("counts sessions, needs-you and changed, with singulars", () => {
    expect(headerText(20, 3, 5)).toBe("20 sessions · 3 need you · 5 changed since you last looked");
    expect(headerText(1, 1, 0)).toBe("1 session · 1 needs you · 0 changed since you last looked");
  });

  it("appends the number running outside Gyrus only when there are some", () => {
    expect(headerText(2, 1, 0, 0)).toBe("2 sessions · 1 needs you · 0 changed since you last looked");
    expect(headerText(2, 1, 0, 3)).toBe("2 sessions · 1 needs you · 0 changed since you last looked · 3 running outside Gyrus");
  });
});

describe("segments", () => {
  it("splits text into plain and marked parts", () => {
    expect(segments("hello world", [[0, 5]])).toEqual([{ t: "hello", m: true }, { t: " world", m: false }]);
    expect(segments("abcabc", [[1, 2], [4, 5]])).toEqual([
      { t: "a", m: false }, { t: "b", m: true }, { t: "ca", m: false }, { t: "b", m: true }, { t: "c", m: false },
    ]);
    expect(segments("abc", [])).toEqual([{ t: "abc", m: false }]);
    expect(segments("", [])).toEqual([]);
  });

  it("ignores ranges past the end of the text", () => {
    expect(segments("ab", [[1, 9]])).toEqual([{ t: "a", m: false }, { t: "b", m: true }]);
  });
});

describe("firstLine", () => {
  it("is the first non-empty line, trimmed", () => {
    expect(firstLine("\n\n  Done.  \nMore")).toBe("Done.");
    expect(firstLine("")).toBe("");
  });
});

describe("summaryVersion", () => {
  it("changes when any summary field changes", () => {
    const a = sum("a", 1);
    expect(summaryVersion(a)).toBe(summaryVersion({ ...a }));
    expect(summaryVersion(a)).not.toBe(summaryVersion({ ...a, at: 2 }));
    expect(summaryVersion(a)).not.toBe(summaryVersion({ ...a, question: "q2" }));
    expect(summaryVersion(a)).not.toBe(summaryVersion({ ...a, answer: "a2" }));
    expect(summaryVersion(a)).not.toBe(summaryVersion({ ...a, count: 2 }));
    expect(summaryVersion(undefined)).toBe("");
  });
});

describe("summaryVersion ignores activity", () => {
  it("a status change that only bumps activity keeps the cached history", () => {
    const a = sum("a", 1);
    expect(summaryVersion({ ...a, activity: 99 })).toBe(summaryVersion(a));
  });
});

describe("HistoryCache", () => {
  const ex = (q: string): Exchange => ({ question: q, answer: "a", tools: 0, at: 0, last: "a" });

  it("fetches once per version, then serves the cache", async () => {
    const fetch = vi.fn(async (sid: string) => [ex(sid)]);
    const c = new HistoryCache(fetch, 1000);
    expect(c.get("a", "v1")).toEqual({ state: "loading" });
    expect(c.get("a", "v1")).toEqual({ state: "loading" });
    await Promise.resolve();
    await Promise.resolve();
    expect(c.get("a", "v1")).toEqual({ state: "ready", exchanges: [ex("a")] });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("fetches again when the summary version changes", async () => {
    const fetch = vi.fn(async (sid: string) => [ex(sid)]);
    const c = new HistoryCache(fetch, 1000);
    c.get("a", "v1");
    await Promise.resolve();
    c.get("a", "v2");
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("peek never fetches", () => {
    const fetch = vi.fn(async () => []);
    const c = new HistoryCache(fetch, 1000);
    expect(c.peek("a", "v1")).toBeUndefined();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("gives up on a reply that never comes (disconnect), and tries again on the next get", () => {
    vi.useFakeTimers();
    try {
      const fetch = vi.fn(() => new Promise<Exchange[]>(() => {}));
      const c = new HistoryCache(fetch, 1000);
      const seen = vi.fn();
      c.subscribe(seen);
      c.get("a", "v1");
      vi.advanceTimersByTime(1001);
      expect(c.peek("a", "v1")).toEqual({ state: "failed" });
      expect(seen).toHaveBeenCalled();
      c.get("a", "v1");
      expect(fetch).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("drops a late reply for an old version", async () => {
    let resolveOld: (e: Exchange[]) => void = () => {};
    const fetch = vi.fn()
      .mockImplementationOnce(() => new Promise<Exchange[]>((r) => { resolveOld = r; }))
      .mockImplementationOnce(() => new Promise<Exchange[]>(() => {}));
    const c = new HistoryCache(fetch, 1000);
    c.get("a", "v1");
    c.get("a", "v2");
    resolveOld([ex("old")]);
    await Promise.resolve();
    expect(c.peek("a", "v2")).toEqual({ state: "loading" });
  });

  it("asks one session at a time, so a burst doesn't hold up the hub", async () => {
    const waits: Array<(e: Exchange[]) => void> = [];
    const fetch = vi.fn(() => new Promise<Exchange[]>((r) => { waits.push(r); }));
    const c = new HistoryCache(fetch, 1000);
    c.get("a", "v");
    c.get("b", "v");
    c.get("c", "v");
    expect(fetch.mock.calls.map((x) => (x as unknown as string[])[0])).toEqual(["a"]);
    waits[0]([]);
    await Promise.resolve();
    await Promise.resolve();
    expect(fetch.mock.calls.map((x) => (x as unknown as string[])[0])).toEqual(["a", "b"]);
  });

  it("a priority get (an expanded card) jumps the queue", async () => {
    const waits: Array<(e: Exchange[]) => void> = [];
    const fetch = vi.fn((_sid: string) => new Promise<Exchange[]>((r) => { waits.push(r); }));
    const c = new HistoryCache(fetch, 1000);
    c.get("a", "v");
    c.get("b", "v");
    c.get("c", "v");
    c.get("c", "v", true);
    waits[0]([]);
    await Promise.resolve();
    await Promise.resolve();
    expect(fetch.mock.calls.map((x) => x[0])).toEqual(["a", "c"]);
  });

  it("times each request from when it is sent, not from when it was queued", () => {
    vi.useFakeTimers();
    try {
      const fetch = vi.fn(() => new Promise<Exchange[]>(() => {}));
      const c = new HistoryCache(fetch, 1000);
      c.get("a", "v");
      c.get("b", "v");
      vi.advanceTimersByTime(1001);
      expect(c.peek("a", "v")).toEqual({ state: "failed" });
      expect(c.peek("b", "v")).toEqual({ state: "loading" });
      vi.advanceTimersByTime(1000);
      expect(c.peek("b", "v")).toEqual({ state: "failed" });
    } finally {
      vi.useRealTimers();
    }
  });

  it("dropQueued forgets queued background fetches (Catch up closed), keeps priority ones and the one in flight", async () => {
    const waits: Array<(e: Exchange[]) => void> = [];
    const fetch = vi.fn((_sid: string) => new Promise<Exchange[]>((r) => { waits.push(r); }));
    const c = new HistoryCache(fetch, 1000);
    c.get("a", "v");
    c.get("b", "v");
    c.get("c", "v", true);
    c.get("d", "v");
    c.dropQueued();
    expect(c.peek("b", "v")).toBeUndefined();
    expect(c.peek("d", "v")).toBeUndefined();
    expect(c.peek("a", "v")).toEqual({ state: "loading" });
    waits[0]([]);
    await Promise.resolve();
    await Promise.resolve();
    expect(fetch.mock.calls.map((x) => x[0])).toEqual(["a", "c"]);
    expect(c.peek("a", "v")).toEqual({ state: "ready", exchanges: [] });
  });

  it("forget drops a closed session's entry and its queued fetch", async () => {
    const waits: Array<(e: Exchange[]) => void> = [];
    const fetch = vi.fn((_sid: string) => new Promise<Exchange[]>((r) => { waits.push(r); }));
    const c = new HistoryCache(fetch, 1000);
    c.get("a", "v");
    c.get("b", "v");
    c.forget("b");
    c.forget("a");
    expect(c.peek("a", "v")).toBeUndefined();
    waits[0]([]);
    await Promise.resolve();
    await Promise.resolve();
    expect(c.peek("a", "v")).toBeUndefined(); // the late reply isn't stored
    expect(fetch.mock.calls.map((x) => x[0])).toEqual(["a"]); // b was never asked for
  });

  it("forgetting the session in flight frees the queue at once (its reply will never come)", () => {
    const fetch = vi.fn((_sid: string) => new Promise<Exchange[]>(() => {}));
    const c = new HistoryCache(fetch, 1000);
    c.get("a", "v");
    c.get("b", "v");
    c.forget("a");
    expect(fetch.mock.calls.map((x) => x[0])).toEqual(["a", "b"]);
  });

  it("tells subscribers when an entry settles", async () => {
    const c = new HistoryCache(async () => [ex("x")], 1000);
    const seen = vi.fn();
    const off = c.subscribe(seen);
    c.get("a", "v1");
    await Promise.resolve();
    await Promise.resolve();
    expect(seen).toHaveBeenCalledTimes(1);
    off();
    c.get("b", "v1");
    await Promise.resolve();
    await Promise.resolve();
    expect(seen).toHaveBeenCalledTimes(1);
  });

  describe("view (stale-while-revalidate)", () => {
    const flush = async () => { await Promise.resolve(); await Promise.resolve(); };

    it("is pending, with nothing to show, before the first history arrives", () => {
      const c = new HistoryCache(() => new Promise<Exchange[]>(() => {}), 1000);
      expect(c.view("a", "v1")).toEqual({ exchanges: undefined, pending: true, failed: false });
      c.get("a", "v1");
      expect(c.view("a", "v1")).toEqual({ exchanges: undefined, pending: true, failed: false });
    });

    it("serves the ready history", async () => {
      const c = new HistoryCache(async () => [ex("x")], 1000);
      c.get("a", "v1");
      await flush();
      expect(c.view("a", "v1")).toEqual({ exchanges: [ex("x")], pending: false, failed: false });
    });

    it("keeps serving the last ready history while a newer version loads, and before it is asked for", async () => {
      let n = 0;
      const waits: Array<(e: Exchange[]) => void> = [];
      const c = new HistoryCache(() => (n++ === 0 ? Promise.resolve([ex("old")]) : new Promise<Exchange[]>((r) => { waits.push(r); })), 1000);
      c.get("a", "v1");
      await flush();
      expect(c.view("a", "v2")).toEqual({ exchanges: [ex("old")], pending: true, failed: false }); // not asked yet
      c.get("a", "v2");
      expect(c.peek("a", "v2")).toEqual({ state: "loading" });
      expect(c.view("a", "v2")).toEqual({ exchanges: [ex("old")], pending: true, failed: false });
      waits[0]([ex("old"), ex("new")]);
      await flush();
      expect(c.view("a", "v2")).toEqual({ exchanges: [ex("old"), ex("new")], pending: false, failed: false });
    });

    it("keeps the last ready history when a newer fetch fails", async () => {
      vi.useFakeTimers();
      try {
        let n = 0;
        const c = new HistoryCache(() => (n++ === 0 ? Promise.resolve([ex("old")]) : new Promise<Exchange[]>(() => {})), 1000);
        c.get("a", "v1");
        await flush();
        c.get("a", "v2");
        vi.advanceTimersByTime(1001);
        expect(c.view("a", "v2")).toEqual({ exchanges: [ex("old")], pending: false, failed: true });
      } finally {
        vi.useRealTimers();
      }
    });

    it("forget drops the stale history too", async () => {
      const c = new HistoryCache(async () => [ex("x")], 1000);
      c.get("a", "v1");
      await flush();
      c.forget("a");
      expect(c.view("a", "v1").exchanges).toBeUndefined();
    });
  });
});

describe("emptyText", () => {
  it("says Searching while a history the filter needs is still loading, not Nothing matches", () => {
    expect(emptyText(3, "older", true)).toBe("Searching…");
    expect(emptyText(3, "older", false)).toBe("Nothing matches “older”");
    expect(emptyText(0, "", false)).toBe("No sessions yet");
    expect(emptyText(0, "x", true)).toBe("No sessions yet");
  });
});
