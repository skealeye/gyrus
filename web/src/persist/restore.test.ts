import { describe, expect, it, vi } from "vitest";
import { empty, type Placement } from "../layout/placement";
import { SpawnError } from "../net/hubClient";
import { cleared, failText, noteStays, loadRestore, openFolderTarget, pinRestored, planRestore, readRestore, restartResume, restoreMessage, resumeOf, seatRestored,
  shouldSnapshot, snapshotOf, spawnWithin, SPAWN_DEADLINE_MS, type SavedSession } from "./restore";

const rec = (cwd: string, extra: Partial<SavedSession> = {}): SavedSession => ({
  cwd, name: cwd.split("\\").at(-1)!, claudeId: null, model: null, effort: null, verbose: false, slot: null, minimized: false, pinned: false, ...extra,
});
const slots = (n: number, tooSmall: number[] = []): Placement => ({ ...empty(), slots: Array(n).fill(null), tooSmall });

describe("planRestore", () => {
  it("keys follow saved order", () => {
    const plan = planRestore([rec("D:\\a"), rec("D:\\b"), rec("D:\\c")], { cwd: "D:\\a", explicit: false });
    expect(plan.tiles.map((t) => [t.key, t.cwd, t.name])).toEqual([[0, "D:\\a", "a"], [1, "D:\\b", "b"], [2, "D:\\c", "c"]]);
    expect(plan.openNewIn).toBeNull();
    expect(plan.focus).toBe(0);
  });

  it("explicit launch focuses a restored session in that folder", () => {
    const plan = planRestore([rec("D:\\a"), rec("D:\\b", { minimized: true }), rec("D:\\B")], { cwd: "d:\\b", explicit: true });
    expect(plan.focus).toBe(1);
    expect(plan.openNewIn).toBeNull();
  });

  it("explicit launch in a new folder opens one there", () => {
    const plan = planRestore([rec("D:\\a"), rec("D:\\b")], { cwd: "D:\\new", explicit: true });
    expect(plan.openNewIn).toBe("D:\\new");
    expect(plan.tiles).toHaveLength(2);
  });

  it("a launch without a folder argument opens nothing new beside restored sessions", () => {
    expect(planRestore([rec("D:\\a")], { cwd: "D:\\elsewhere", explicit: false }).openNewIn).toBeNull();
  });

  it("nothing saved opens launch folder", () => {
    const plan = planRestore([], { cwd: "D:\\here", explicit: false });
    expect(plan).toEqual({ tiles: [], open: [], minimized: [], pinned: [], focus: null, openNewIn: "D:\\here", asleepCount: 0 });
  });

  it("two tiles in one folder keep their own ids", () => {
    const plan = planRestore([rec("D:\\a", { claudeId: "c1", model: "opus" }), rec("D:\\a", { claudeId: "c2", name: "a · 2", verbose: true })], { cwd: "D:\\a", explicit: false });
    expect(plan.tiles.map((t) => t.name)).toEqual(["a", "a · 2"]);
    expect(plan.tiles.map((t) => (t.resume ? resumeOf(t.resume) : null))).toEqual([
      { id: "c1", model: "opus", verbose: false },
      { id: "c2", verbose: true },
    ]);
  });

  it("a record without a conversation spawns fresh", () => {
    const plan = planRestore([rec("D:\\a")], { cwd: "D:\\a", explicit: false });
    expect(plan.tiles[0].resume).toBeNull();
  });

  it("minimized and pinned carried over", () => {
    const plan = planRestore([rec("D:\\a", { slot: 1, pinned: true }), rec("D:\\b", { minimized: true, slot: null }), rec("D:\\c", { slot: 0 })], { cwd: "D:\\a", explicit: false });
    expect(plan.open).toEqual([{ key: 0, slot: 1 }, { key: 2, slot: 0 }]);
    expect(plan.minimized).toEqual([1]);
    expect(plan.pinned).toEqual([0]);
  });

  it("a blank saved name falls back to the folder's name", () => {
    const plan = planRestore([rec("D:\\a", { name: " " })], { cwd: "D:\\a", explicit: false });
    expect(plan.tiles[0].name).toBe("a");
  });
});

describe("seatRestored", () => {
  it("puts each session in its saved slot", () => {
    const p = seatRestored(slots(4), [{ key: 0, slot: 2 }, { key: 1, slot: 0 }], 4);
    expect(p.slots).toEqual([1, null, 0, null]);
  });

  it("out-of-range or too-small slot lands normally", () => {
    const p = seatRestored(slots(3, [1]), [{ key: 0, slot: 7 }, { key: 1, slot: 1 }, { key: 2, slot: null }], 3);
    expect(p.slots).toEqual([0, null, 1]);
    expect(p.slots).not.toContain(2); // no room left: minimized, nothing evicted
  });

  it("a taken slot lands normally, and saved slots are claimed before others land", () => {
    const p = seatRestored(slots(3), [{ key: 0, slot: null }, { key: 1, slot: 0 }, { key: 2, slot: 0 }], 3);
    expect(p.slots).toEqual([1, 0, 2]);
  });
});

describe("snapshotOf", () => {
  it("snapshotOf marks minimized and pinned", () => {
    let p = slots(3);
    p = { ...p, slots: [2, null, 0], pinned: new Set([0]), bumpedSlot: { 3: 1 }, bumped: [3] };
    const tiles = [{ key: 0 }, { key: 1 }, { key: 2 }, { key: 3 }, { key: 4 }];
    const sids = new Map([[0, "s0"], [1, "s1"], [2, "s2"], [3, "s3"]]);
    expect(snapshotOf(tiles, p, sids, { 0: "a", 1: "b", 2: "c", 3: "d", 4: "e" })).toEqual([
      { sid: "s0", name: "a", slot: 2, minimized: false, pinned: true },
      { sid: "s1", name: "b", slot: null, minimized: true, pinned: false },
      { sid: "s2", name: "c", slot: 0, minimized: false, pinned: false },
      { sid: "s3", name: "d", slot: 1, minimized: false, pinned: false }, // bumped by a shrink: off the field for now
    ]);
  });

  it("a gray tile is kept as its saved record, with its current name and place", () => {
    const p = { ...slots(2), slots: [null, 1] as (number | null)[], pinned: new Set([1]) };
    const gone = rec("D:\\gone", { claudeId: "cg", slot: 0, pinned: false, name: "old" });
    const tiles = [{ key: 0 }, { key: 1, saved: gone }];
    expect(snapshotOf(tiles, p, new Map([[0, "s0"]]), { 0: "a", 1: "Gone" })).toEqual([
      { sid: "s0", name: "a", slot: null, minimized: true, pinned: false },
      { saved: { ...gone, name: "Gone", slot: 1, minimized: false, pinned: true } },
    ]);
  });
});

describe("spawnWithin", () => {
  it("a spawn past its deadline fails as a start failure, and a late session is handed back to stop", async () => {
    vi.useFakeTimers();
    try {
      let answer!: (sid: string) => void;
      const late: string[] = [];
      const p = spawnWithin(new Promise<string>((r) => { answer = r; }), SPAWN_DEADLINE_MS, (sid) => late.push(sid));
      const got = p.catch((e: SpawnError) => e);
      await vi.advanceTimersByTimeAsync(SPAWN_DEADLINE_MS);
      const err = await got;
      expect(err).toBeInstanceOf(SpawnError);
      expect(err).toMatchObject({ reason: "start", message: "Claude didn't start in time." });
      answer("s-late");
      await vi.advanceTimersByTimeAsync(0);
      expect(late).toEqual(["s-late"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("an answer in time passes straight through", async () => {
    expect(await spawnWithin(Promise.resolve("s1"), 1000, () => { throw new Error("not late"); })).toBe("s1");
    await expect(spawnWithin(Promise.reject(new SpawnError("folder", "x")), 1000, () => {})).rejects.toMatchObject({ reason: "folder" });
  });

  it("restored tiles get 20 s", () => {
    expect(SPAWN_DEADLINE_MS).toBe(20_000);
  });
});

describe("restartResume", () => {
  it("restarts into the tile's own conversation when its id is known, else the folder's latest", () => {
    expect(restartResume("cid-7")).toEqual({ id: "cid-7" });
    expect(restartResume(undefined)).toBe("continue");
    expect(restartResume("")).toBe("continue");
  });
});

describe("restoreMessage", () => {
  it("restoreMessage variants", () => {
    expect(restoreMessage(3, 3, "ask")).toEqual({ text: "Picked up 3 sessions from last time", askAgain: false });
    expect(restoreMessage(1, 1, "ask")).toEqual({ text: "Picked up 1 session from last time", askAgain: false });
    expect(restoreMessage(3, 4, "keep")).toEqual({ text: "Picked up 3 of 4 sessions from last time", askAgain: true });
    expect(restoreMessage(0, 0, "close")).toEqual({ text: "Started fresh, as you chose on close", askAgain: true });
    expect(restoreMessage(0, 0, "ask")).toBeNull();
    expect(restoreMessage(0, 0, "keep")).toEqual({ text: "Closing won't ask, as you chose", askAgain: true });
    expect(restoreMessage(0, 0, "ask", true)).toEqual({ text: "Couldn't read last time's sessions. They're kept, and this run won't be saved.", askAgain: false });
    expect(restoreMessage(0, 0, "close", true)?.askAgain).toBe(true);
  });
});

describe("noteStays", () => {
  it("a note with Ask me again on close stays until dismissed", () => {
    expect(noteStays({ askAgain: true })).toBe(true);
    expect(noteStays({ askAgain: false })).toBe(false);
  });
});

describe("shouldSnapshot", () => {
  it("only once restore is done, and never in an unreadable run", () => {
    expect(shouldSnapshot(false, false)).toBe(false);
    expect(shouldSnapshot(true, false)).toBe(true);
    expect(shouldSnapshot(true, true)).toBe(false);
    expect(shouldSnapshot(false, true)).toBe(false);
  });
});

describe("openFolderTarget", () => {
  it("finds the first tile in that folder, or none", () => {
    const tiles = [{ key: 3, cwd: "D:\\a" }, { key: 5, cwd: "D:\\b" }, { key: 6, cwd: "d:/b" }];
    expect(openFolderTarget(tiles, "D:/B")).toBe(5);
    expect(openFolderTarget(tiles, "D:\\c")).toBeNull();
  });
});

describe("failText", () => {
  it("words folder and conversation here, and shows Claude's own message otherwise", () => {
    expect(failText("folder", "D:\\old-site", "hub text")).toBe("The folder D:\\old-site is gone.");
    expect(failText("conversation", "D:\\a", "hub text")).toBe("Its conversation can't be found.");
    expect(failText("start", "D:\\a", "claude: not found")).toBe("claude: not found");
  });
});

describe("cleared and pinRestored", () => {
  it("empties the slots but keeps too-small ones, then pins only field sessions", () => {
    const p = cleared({ ...slots(3, [2]), slots: [0, 1, null], pinned: new Set([1]), lastFocus: { 0: 3 } });
    expect(p.slots).toEqual([null, null, null]);
    expect(p.tooSmall).toEqual([2]);
    expect(p.pinned.size).toBe(0);
    const q = pinRestored(seatRestored(p, [{ key: 4, slot: 1 }], 3), [4, 5]);
    expect([...q.pinned]).toEqual([4]);
  });
});

describe("auto-resume in records", () => {
  it("readRestore and resumeOf keep the switch only when off", () => {
    const got = readRestore({ sessions: [{ cwd: "D:\\a", name: "a", claudeId: "c1", autoResume: false }, { cwd: "D:\\b", name: "b", autoResume: true }] });
    expect(got).not.toBe("unreadable");
    const [a, b] = got as ReturnType<typeof rec>[];
    expect(a.autoResume).toBe(false);
    expect(b).not.toHaveProperty("autoResume");
    expect(resumeOf(a)).toEqual({ id: "c1", verbose: false, autoResume: false });
    expect(resumeOf(rec("D:\\c", { claudeId: "c2" }))).not.toHaveProperty("autoResume");
  });
});

describe("readRestore", () => {
  it("keeps good records, drops bad ones, and reports an unreadable file", () => {
    expect(readRestore({ unreadable: true })).toBe("unreadable");
    expect(readRestore(null)).toBe("unreadable");
    expect(readRestore({ sessions: "x" })).toEqual([]);
    expect(readRestore({ sessions: [{ cwd: "D:\\a", name: "a", claudeId: "c1", slot: 2, pinned: true }, { name: "no cwd" }, 7] })).toEqual([
      { cwd: "D:\\a", name: "a", claudeId: "c1", model: null, effort: null, verbose: false, slot: 2, minimized: false, pinned: true },
    ]);
  });
});

describe("loadRestore", () => {
  it("reads the sessions and the remembered choice", async () => {
    const api = { restore_state: async () => ({ sessions: [{ cwd: "D:\\a", name: "a" }] }), close_prefs: async () => "keep" };
    const r = await loadRestore(api, async () => {});
    expect(r).toMatchObject({ unreadable: false, remembered: "keep" });
    expect(r.saved.map((s) => s.cwd)).toEqual(["D:\\a"]);
  });

  it("retries an unreadable file 3 times, 1 s apart, then starts fresh unsaved", async () => {
    let calls = 0;
    const waits: number[] = [];
    const api = { restore_state: async () => { calls++; return { unreadable: true }; }, close_prefs: async () => "close" };
    expect(await loadRestore(api, async (ms) => { waits.push(ms); })).toEqual({ saved: [], unreadable: true, remembered: "close" });
    expect(calls).toBe(4);
    expect(waits).toEqual([1000, 1000, 1000]);
  });

  it("a read that succeeds on a retry restores normally; a failed bridge call counts as unreadable", async () => {
    let calls = 0;
    const api = { restore_state: () => (++calls === 1 ? Promise.reject(new Error("bridge")) : Promise.resolve({ sessions: [] })) };
    expect(await loadRestore(api, async () => {})).toEqual({ saved: [], unreadable: false, remembered: "ask" });
    expect(calls).toBe(2);
  });
});

describe("sleeping tabs (v1.0.37)", () => {
  const z = (cwd: string, extra: Partial<SavedSession> = {}) => rec(cwd, { claudeId: "c", minimized: true, asleep: true, sleptAt: 5, ...extra });
  it("readRestore keeps asleep and sleptAt, and adds nothing to awake records", () => {
    const got = readRestore({ sessions: [{ cwd: "D:\\a", name: "a", asleep: true, sleptAt: 123 }, { cwd: "D:\\b", name: "b", asleep: "x" }, { cwd: "D:\\c", name: "c", asleep: true }] });
    expect(got).not.toBe("unreadable");
    const [a, b, c] = got as SavedSession[];
    expect([a.asleep, a.sleptAt]).toEqual([true, 123]);
    expect(b).not.toHaveProperty("asleep");
    expect([c.asleep, c.sleptAt]).toEqual([true, null]);
  });
  it("planRestore never opens, pins or focuses a sleeper, and marks it asleep", () => {
    const plan = planRestore([z("D:\\a", { slot: 0, minimized: false, pinned: true }), rec("D:\\b", { slot: 1 })], { cwd: "D:\\a", explicit: true });
    expect(plan.tiles.map((t) => !!t.asleep)).toEqual([true, false]);
    expect(plan.tiles[0].resume).toBeNull(); // nothing to spawn
    expect(plan.open).toEqual([{ key: 1, slot: 1 }]);
    expect(plan.minimized).toEqual([]);
    expect(plan.pinned).toEqual([]);
    expect(plan.focus).toBe(1);
    expect(plan.openNewIn).toBe("D:\\a"); // its folder handed over: openFolderTarget wakes the sleeper there
    expect(plan.asleepCount).toBe(1);
  });
  it("only sleepers saved: nothing opens and the launch folder isn't opened", () => {
    const plan = planRestore([z("D:\\a")], { cwd: "D:\\home", explicit: false });
    expect(plan.open).toEqual([]);
    expect(plan.focus).toBeNull();
    expect(plan.openNewIn).toBeNull();
  });
  it("openFolderTarget prefers an awake tile, else the sleeper", () => {
    expect(openFolderTarget([{ key: 0, cwd: "D:\\a", asleep: true }, { key: 1, cwd: "D:\\a" }], "D:\\a")).toBe(1);
    expect(openFolderTarget([{ key: 0, cwd: "D:\\a", asleep: true }], "D:\\a")).toBe(0);
  });
  it("snapshotOf writes a sleeper as its saved record, minimized", () => {
    const s = z("D:\\a", { name: "old" });
    expect(snapshotOf([{ key: 3, saved: s }], slots(2), new Map(), { 3: "A" })).toEqual([{ saved: { ...s, name: "A", slot: null, minimized: true, pinned: false } }]);
  });
});
