import { describe, expect, it } from "vitest";
import type { Exchange, SessionStatus, Summary } from "../net/hubClient";
import type { OutsideRow } from "../net/hubClient";
import { asking, isNew, matchCard, matchOutside, moveSel, order, searchTextFor } from "./model";

const st = (state: SessionStatus["state"], ended = false): SessionStatus => ({ state, since: 0, message: "", ended });
const sum = (sid: string, activity: number, over: Partial<Summary> = {}): Summary => ({
  sid, question: "q", answer: "a", at: 1, count: 1, activity, ...over,
});
const ex = (question: string, answer: string, last = answer): Exchange => ({ question, answer, tools: 0, at: 1, last });

describe("order", () => {
  it("groups needs-you, working, idle, ended; newest activity first within a group", () => {
    const statuses: Record<string, SessionStatus> = {
      idleOld: st("idle"), idleNew: st("idle"), work: st("working"), start: st("starting"),
      turn: st("your_turn"), perm: st("permission"), gone: st("idle", true),
    };
    const items = [
      sum("gone", 99), sum("idleOld", 1), sum("work", 5), sum("idleNew", 9), sum("turn", 2), sum("start", 7), sum("perm", 3),
    ];
    expect(order(items, (sid) => statuses[sid]).map((s) => s.sid)).toEqual(
      ["perm", "turn", "start", "work", "idleNew", "idleOld", "gone"],
    );
  });
  it("does not mutate the input and treats an unknown status as idle", () => {
    const items = [sum("a", 1), sum("b", 2)];
    expect(order(items, () => undefined).map((s) => s.sid)).toEqual(["b", "a"]);
    expect(items.map((s) => s.sid)).toEqual(["a", "b"]);
  });
});

describe("asking", () => {
  it("is true for a permission status", () => {
    expect(asking(sum("a", 1, { answer: "Done." }), st("permission"))).toBe(true);
  });
  it("is true when the last paragraph ends with ?", () => {
    expect(asking(sum("a", 1, { answer: "Is this right?  \n" }), st("idle"))).toBe(true);
    expect(asking(sum("a", 1, { answer: "Why? Because.\n\nShall I go on?" }), st("your_turn"))).toBe(true);
  });
  it("sees a ? followed by markdown or closing punctuation", () => {
    for (const a of ["Shall I?**", "(right?)", "right?_", "right?`", 'He said "right?"', "ok [right?]", "right?'", "right? \n**"]) {
      expect(asking(sum("a", 1, { answer: a }), st("idle")), a).toBe(true);
    }
    expect(asking(sum("a", 1, { answer: "Done.**" }), st("idle"))).toBe(false);
  });
  it("is false otherwise", () => {
    expect(asking(sum("a", 1, { answer: "Is it?\n\nDone." }), st("idle"))).toBe(false);
    expect(asking(sum("a", 1, { answer: "" }), st("working"))).toBe(false);
    expect(asking(sum("a", 1, { answer: null }), undefined)).toBe(false);
  });
});

describe("matchCard", () => {
  const latest = sum("s", 1, { question: "Fix the Tray icon", answer: "Done, flicker gone." });
  const hist = [ex("Add dark mode", "Dark mode added to settings"), ex("Fix the Tray icon", "Done, flicker gone.")];

  it("matches everything with an empty filter, showing the latest", () => {
    const m = matchCard("", "Proj", latest, hist);
    expect(m).toMatchObject({ hit: true, earlier: false, shown: { question: "Fix the Tray icon", answer: "Done, flicker gone." } });
    expect(m.ranges).toEqual({ name: [], question: [], answer: [] });
  });
  it("matches the name and shows the latest exchange", () => {
    const m = matchCard("roj", "Proj", latest, hist);
    expect(m).toMatchObject({ hit: true, earlier: false, shown: { question: "Fix the Tray icon" } });
    expect(m.ranges.name).toEqual([[1, 4]]);
  });
  it("matches the latest exchange, case-insensitively, with ranges", () => {
    const m = matchCard("TRAY", "Proj", latest, hist);
    expect(m.hit).toBe(true);
    expect(m.earlier).toBe(false);
    expect(m.ranges.question).toEqual([[8, 12]]);
    expect(m.ranges.answer).toEqual([]);
    const a = matchCard("fl", "Proj", latest, hist);
    expect(a.ranges.answer).toEqual([[6, 8]]);
  });
  it("returns every occurrence", () => {
    const m = matchCard("o", "Foo", sum("s", 1, { question: "oo", answer: "x" }));
    expect(m.ranges.name).toEqual([[1, 2], [2, 3]]);
    expect(m.ranges.question).toEqual([[0, 1], [1, 2]]);
  });
  it("shows the newest matching older exchange, marked earlier", () => {
    const h = [ex("dark one", "a1"), ex("dark two", "a2"), ex("Fix the Tray icon", "Done, flicker gone.")];
    const m = matchCard("dark", "Proj", latest, h);
    expect(m).toMatchObject({ hit: true, earlier: true, shown: { question: "dark two", answer: "a2" } });
    expect(m.ranges.question).toEqual([[0, 4]]);
  });
  it("matches an older answer and shows it", () => {
    const m = matchCard("settings", "Proj", latest, hist);
    expect(m).toMatchObject({ hit: true, earlier: true, shown: { question: "Add dark mode", answer: "Dark mode added to settings" } });
    expect(m.ranges.answer).toEqual([[19, 27]]);
  });
  it("a name match beats an older-history match", () => {
    const m = matchCard("dark", "Dark room", latest, hist);
    expect(m.earlier).toBe(false);
    expect(m.shown?.question).toBe("Fix the Tray icon");
    expect(m.ranges.name).toEqual([[0, 4]]);
  });
  it("a latest match beats an older-history match", () => {
    const h = [ex("tray old", "x"), ex("Fix the Tray icon", "Done, flicker gone.")];
    const m = matchCard("tray", "Proj", latest, h);
    expect(m.earlier).toBe(false);
    expect(m.shown?.question).toBe("Fix the Tray icon");
  });
  it("a match in the latest exchange's earlier text still counts as the latest", () => {
    const h = [ex("Fix the Tray icon", "Looked at wobble first.\n\nDone, flicker gone.", "Done, flicker gone.")];
    const m = matchCard("wobble", "Proj", latest, h);
    expect(m).toMatchObject({ hit: true, earlier: false, shown: { question: "Fix the Tray icon" } });
  });
  it("history older than the summary: its tail is an earlier match, with ranges", () => {
    const newer = sum("s", 2, { question: "Brand new question", answer: "Fresh answer" });
    const m = matchCard("tray", "Proj", newer, hist);
    expect(m).toMatchObject({ hit: true, earlier: true, shown: { question: "Fix the Tray icon" } });
    expect(m.ranges.question).toEqual([[8, 12]]);
  });
  it("no match anywhere is a miss", () => {
    expect(matchCard("zzz", "Proj", latest, hist)).toMatchObject({ hit: false, earlier: false });
  });
  it("without history only the summary is searched", () => {
    expect(matchCard("dark", "Proj", latest).hit).toBe(false);
  });
  it("handles a session with no exchanges", () => {
    const none = sum("s", 1, { question: null, answer: null, at: null, count: 0 });
    expect(matchCard("pro", "Proj", none)).toMatchObject({ hit: true, shown: undefined });
    expect(matchCard("q", "Proj", none).hit).toBe(false);
  });
});

describe("isNew", () => {
  it("is false once looked at after the activity", () => {
    expect(isNew(sum("a", 10), 10)).toBe(false);
    expect(isNew(sum("a", 10), 12)).toBe(false);
  });
  it("a later activity (status flip or transcript change) sets it", () => {
    expect(isNew(sum("a", 11), 10)).toBe(true);
  });
  it("looking again clears it", () => {
    const s = sum("a", 11);
    expect(isNew(s, 10)).toBe(true);
    expect(isNew(s, 11)).toBe(false);
  });
  it("a session never looked at is new once it has activity", () => {
    expect(isNew(sum("a", 5), undefined)).toBe(true);
    expect(isNew(sum("a", 0), undefined)).toBe(false);
  });
});

describe("moveSel", () => {
  it("moves by row and column in the grid and clamps at the edges", () => {
    expect(moveSel(0, "ArrowRight", 7, 3)).toBe(1);
    expect(moveSel(1, "ArrowDown", 7, 3)).toBe(4);
    expect(moveSel(4, "ArrowDown", 7, 3)).toBe(6);
    expect(moveSel(6, "ArrowRight", 7, 3)).toBe(6);
    expect(moveSel(4, "ArrowUp", 7, 3)).toBe(1);
    expect(moveSel(1, "ArrowUp", 7, 3)).toBe(0);
    expect(moveSel(0, "ArrowLeft", 7, 3)).toBe(0);
  });
  it("moves one row at a time in the list", () => {
    expect(moveSel(0, "ArrowDown", 3, 1)).toBe(1);
    expect(moveSel(2, "ArrowDown", 3, 1)).toBe(2);
    expect(moveSel(2, "ArrowUp", 3, 1)).toBe(1);
  });
  it("clamps a stale selection into range for any key", () => {
    expect(moveSel(9, "ArrowUp", 3, 1)).toBe(1);
    expect(moveSel(9, "x", 3, 1)).toBe(2);
    expect(moveSel(-4, "ArrowLeft", 3, 1)).toBe(0);
  });
  it("ignores other keys and empty lists", () => {
    expect(moveSel(2, "a", 5, 3)).toBe(2);
    expect(moveSel(0, "ArrowDown", 0, 3)).toBe(0);
  });
});

describe("searchTextFor", () => {
  it("takes the first line of a multi-line question", () => {
    expect(searchTextFor("fix the bug\nand then the tests\nplease")).toBe("fix the bug");
  });
  it("cuts a long line to 120 characters", () => {
    expect(searchTextFor("a".repeat(300))).toBe("a".repeat(120));
  });
  it("trims leading and trailing whitespace, and skips blank leading lines", () => {
    expect(searchTextFor("  \n  hello world  \nmore")).toBe("hello world");
    expect(searchTextFor("x".repeat(118) + "  yy")).toBe("x".repeat(118));
  });
  it("is empty for a blank question", () => {
    expect(searchTextFor("  \n ")).toBe("");
  });
});

describe("matchOutside", () => {
  const row: OutsideRow = { id: "c1", cwd: "C:\work\Billing", at: 5, question: "why is the invoice late", answer: "The cron job stalls" };
  it("an empty filter is a hit showing the row's exchange", () => {
    const m = matchOutside("", row, "Billing");
    expect(m.hit).toBe(true);
    expect(m.shown).toEqual({ question: "why is the invoice late", answer: "The cron job stalls" });
    expect(m.ranges).toEqual({ name: [], question: [], answer: [] });
  });
  it("matches the name, question and answer with ranges", () => {
    expect(matchOutside("bill", row, "Billing").ranges.name).toEqual([[0, 4]]);
    expect(matchOutside("INVOICE", row, "Billing").ranges.question).toEqual([[11, 18]]);
    expect(matchOutside("stalls", row, "Billing").ranges.answer).toEqual([[13, 19]]);
  });
  it("matches the folder, without highlighting it", () => {
    const m = matchOutside("c:\work", row, "Billing");
    expect(m.hit).toBe(true);
    expect(m.ranges).toEqual({ name: [], question: [], answer: [] });
  });
  it("misses when nothing matches, and copes with a row that has no exchange", () => {
    expect(matchOutside("zzz", row, "Billing").hit).toBe(false);
    const bare = { ...row, question: null, answer: null };
    expect(matchOutside("", bare, "Billing").shown).toBeUndefined();
    expect(matchOutside("bill", bare, "Billing").hit).toBe(true);
  });
});
