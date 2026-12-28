import { describe, expect, it } from "vitest";
import type { AgentRow } from "../net/hubClient";
import { MAX_VISIBLE, allRows, durationText, listRows, listTitle, menuLabel, merge, sameListed, shouldBump } from "./model";

const row = (id: string, started: number, over: Partial<AgentRow> = {}): AgentRow => ({
  id, kind: "agent", task: "t", type: "general-purpose", started, now: "Thinking…", ...over,
});

describe("durationText", () => {
  it("formats seconds, minutes and hours", () => {
    expect(durationText(0)).toBe("0s");
    expect(durationText(44)).toBe("44s");
    expect(durationText(59.9)).toBe("59s");
    expect(durationText(60)).toBe("1m 00s");
    expect(durationText(316)).toBe("5m 16s");
    expect(durationText(3599)).toBe("59m 59s");
    expect(durationText(3600)).toBe("1h 00m");
    expect(durationText(3720)).toBe("1h 02m");
    expect(durationText(7200 + 11 * 60 + 5)).toBe("2h 11m");
  });
  it("treats negative and NaN as 0s", () => {
    expect(durationText(-5)).toBe("0s");
    expect(durationText(NaN)).toBe("0s");
  });
});

describe("allRows", () => {
  it("orders oldest first across sessions", () => {
    const out = allRows({ a: [row("a1", 30), row("a2", 10)], b: [row("b1", 20)] }, ["a", "b"]);
    expect(out.map((x) => [x.sid, x.row.id])).toEqual([["a", "a2"], ["b", "b1"], ["a", "a1"]]);
  });
  it("breaks ties by session order, then input order", () => {
    const out = allRows({ a: [row("a1", 5), row("a2", 5)], b: [row("b1", 5)] }, ["b", "a"]);
    expect(out.map((x) => x.row.id)).toEqual(["b1", "a1", "a2"]);
  });
  it("skips sessions missing from the order and empty ones", () => {
    expect(allRows({ a: [], b: [row("b1", 1)] }, ["a", "zzz"])).toEqual([]);
  });
});

describe("merge", () => {
  it("keeps row identity and order, appending new rows", () => {
    const prev = [row("x", 1), row("y", 2)];
    const next = [row("z", 3), row("y", 2, { now: "Reading a.py" }), row("x", 1)];
    const { rows } = merge(prev, next);
    expect(rows.map((r) => r.id)).toEqual(["x", "y", "z"]);
    expect(rows[1].now).toBe("Reading a.py");
  });
  it("reports leaving rows", () => {
    const prev = [row("x", 1), row("y", 2)];
    const { rows, leaving } = merge(prev, [row("y", 2)]);
    expect(rows.map((r) => r.id)).toEqual(["y"]);
    expect(leaving.map((r) => r.id)).toEqual(["x"]);
  });
});

describe("listTitle", () => {
  it("names the session or every session", () => {
    expect(listTitle("api")).toBe("Agents working · api");
    expect(listTitle(null)).toBe("Agents working · every session");
  });
  it("shows 8 rows before scrolling", () => expect(MAX_VISIBLE).toBe(8));
});

describe("shouldBump", () => {
  it("bumps when the count changes, never on the first render", () => {
    expect(shouldBump(null, 3)).toBe(false);
    expect(shouldBump(3, 3)).toBe(false);
    expect(shouldBump(3, 4)).toBe(true);
    expect(shouldBump(4, 2)).toBe(true);
    expect(shouldBump(0, 1)).toBe(true);
  });
  it("does not bump a chip that is hiding (down to 0)", () => {
    expect(shouldBump(1, 0)).toBe(false);
  });
});

describe("menuLabel", () => {
  it("reads Agents (N) in the folded ⋯ menu", () => {
    expect(menuLabel(0)).toBe("Agents (0)");
    expect(menuLabel(3)).toBe("Agents (3)");
  });
});

describe("listRows", () => {
  const live = (r: AgentRow) => ({ row: r, leaving: false });
  it("keeps the shown order, updates rows in place and appends new ones", () => {
    const prev = [live(row("a", 1)), live(row("b", 2))];
    const next = listRows(prev, [row("c", 0), row("b", 2, { now: "Reading x" }), row("a", 1)]);
    expect(next.map((x) => x.row.id)).toEqual(["a", "b", "c"]);
    expect(next[1].row.now).toBe("Reading x");
    expect(next.every((x) => !x.leaving)).toBe(true);
  });
  it("keeps a finished row in its place, marked leaving, until it is removed", () => {
    const prev = [live(row("a", 1)), live(row("b", 2)), live(row("c", 3))];
    const next = listRows(prev, [row("a", 1), row("c", 3)]);
    expect(next.map((x) => [x.row.id, x.leaving])).toEqual([["a", false], ["b", true], ["c", false]]);
    // still gone on the next update: it stays leaving (its slide-out timer removes it)
    expect(listRows(next, [row("c", 3)]).map((x) => [x.row.id, x.leaving])).toEqual([["a", true], ["b", true], ["c", false]]);
  });
  it("brings a leaving row back if it shows up again", () => {
    const prev = [live(row("a", 1)), { row: row("b", 2), leaving: true }];
    expect(listRows(prev, [row("a", 1), row("b", 2)]).map((x) => x.leaving)).toEqual([false, false]);
  });
  it("starts from nothing", () => {
    expect(listRows([], [row("a", 1)])).toEqual([live(row("a", 1))]);
  });
});

describe("sameListed", () => {
  const r1 = row("a", 1), r2 = row("b", 2);
  it("is true for the same rows in the same order, even in a new array of new wrappers", () => {
    expect(sameListed([{ sid: "s", row: r1 }, { sid: "t", row: r2 }], [{ sid: "s", row: r1 }, { sid: "t", row: r2 }])).toBe(true);
    expect(sameListed([], [])).toBe(true);
  });
  it("is false when a row changed (a new object), moved, came or went, or moved to another session", () => {
    expect(sameListed([{ sid: "s", row: r1 }], [{ sid: "s", row: { ...r1 } }])).toBe(false);
    expect(sameListed([{ sid: "s", row: r1 }, { sid: "s", row: r2 }], [{ sid: "s", row: r2 }, { sid: "s", row: r1 }])).toBe(false);
    expect(sameListed([{ sid: "s", row: r1 }], [])).toBe(false);
    expect(sameListed([{ sid: "s", row: r1 }], [{ sid: "t", row: r1 }])).toBe(false);
  });
});
