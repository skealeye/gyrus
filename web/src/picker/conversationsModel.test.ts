import { describe, expect, it } from "vitest";
import type { ConversationRow } from "../net/hubClient";
import { actionLabel, enterConfirms, filterRows, page, PAGE, tileFor, whenText } from "./conversationsModel";

const row = (over: Partial<ConversationRow> = {}): ConversationRow => ({
  id: "c1", first: "set up the hub", last: "ship it", at: 100, mtime: 100, count: 3,
  questions: ["set up the hub", "fix the login bug", "ship it"], tag: null, ...over,
});

describe("actionLabel", () => {
  it("names the confirm button for each choice", () => {
    expect(actionLabel(null)).toBe("Start");
    expect(actionLabel(row({ tag: "open", sid: "s1" }))).toBe("Go to its tile");
    expect(actionLabel(row({ tag: "outside" }))).toBe("Bring into Gyrus");
    expect(actionLabel(row())).toBe("Resume");
  });
});

describe("filterRows", () => {
  const rows = [row(), row({ id: "c2", first: "write docs", last: "thanks", questions: ["write docs", "thanks"] })];
  it("an empty search keeps every row, unhighlighted", () => {
    expect(filterRows(rows, "  ")).toEqual(rows.map((r) => ({ row: r, ranges: { first: [], last: [] } })));
  });
  it("matches a middle question, case-insensitive", () => {
    const out = filterRows(rows, "LOGIN");
    expect(out.map((x) => x.row.id)).toEqual(["c1"]);
    expect(out[0].ranges).toEqual({ first: [], last: [] }); // the match is in a question not shown
  });
  it("highlights matches in the first and last questions", () => {
    const out = filterRows(rows, "t");
    expect(out.map((x) => x.row.id)).toEqual(["c1", "c2"]);
    expect(out[0].ranges.first).toEqual([[2, 3], [7, 8]]);
    expect(out[0].ranges.last).toEqual([[6, 7]]);
    expect(out[1].ranges.first).toEqual([[3, 4]]);
    expect(out[1].ranges.last).toEqual([[0, 1]]);
  });
  it("no match leaves nothing", () => {
    expect(filterRows(rows, "zebra")).toEqual([]);
  });
});

describe("page", () => {
  const many = Array.from({ length: 40 }, (_, i) => i);
  it("shows 20, then 40, and says when more remain", () => {
    expect(PAGE).toBe(20);
    expect(page(many, PAGE)).toEqual({ rows: many.slice(0, 20), more: true });
    expect(page(many, 2 * PAGE)).toEqual({ rows: many, more: false });
    expect(page(many.slice(0, 5), PAGE)).toEqual({ rows: many.slice(0, 5), more: false });
  });
});

describe("whenText", () => {
  const now = 1_000_000;
  it("reads like the mockup", () => {
    expect(whenText(now, now - 20)).toBe("now");
    expect(whenText(now, now - 5 * 60)).toBe("5 min ago");
    expect(whenText(now, now - 2 * 3600)).toBe("2h ago");
    expect(whenText(now, now - 30 * 3600)).toBe("yesterday");
    expect(whenText(now, now - 3 * 86400)).toBe("3 days ago");
    expect(whenText(now, now - 9 * 86400)).toBe("last week");
    expect(whenText(now, now - 21 * 86400)).toBe("3 weeks ago");
    expect(whenText(now, now - 90 * 86400)).toBe("3 months ago");
    expect(whenText(now, null)).toBe("");
  });
});

describe("tileFor", () => {
  const sids = new Map([[1, "s1"], [2, "s2"]]);
  const ids: Record<string, string> = { s1: "c1", s2: "c2" };
  const idOf = (s: string) => ids[s];
  it("finds the tile by the row's session id", () => {
    expect(tileFor(sids, "s2", "zzz", idOf)).toBe(2);
  });
  it("without a session id, finds the tile by Claude conversation id", () => {
    expect(tileFor(sids, undefined, "c1", idOf)).toBe(1);
    expect(tileFor(sids, "gone", "c2", idOf)).toBe(2);
  });
  it("no tile shows it: undefined", () => {
    expect(tileFor(sids, undefined, "c9", idOf)).toBeUndefined();
  });
  it("an open row without a session id still says Go to its tile", () => {
    expect(actionLabel(row({ tag: "open" }))).toBe("Go to its tile");
  });
});

describe("enterConfirms", () => {
  it("is a no-op when the search has text and nothing matches", () => {
    expect(enterConfirms("zzz", 0)).toBe(false);
    expect(enterConfirms("zzz", 2)).toBe(true);
    expect(enterConfirms("  ", 0)).toBe(true); // blank search: Enter starts a new conversation as before
    expect(enterConfirms("", 3)).toBe(true);
  });
});
