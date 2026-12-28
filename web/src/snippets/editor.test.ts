import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NAME_MAX, moveSnippet, type Snippet } from "./model";
import { checkDraft, createUndoWindow, removeAt, reorderKeepingEdit, restoreAt, scopeLabel, upsert, UNDO_MS } from "./editor";
import { matchSettings } from "../settings/search";
import { ALL_ENTRIES } from "../settings/sections";

const mk = (id: string, over: Partial<Snippet> = {}): Snippet => ({ id, name: id, text: `text ${id}`, mode: "send", project: null, ...over });
const ids = (l: Snippet[]) => l.map((s) => s.id);

describe("undo window", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("restores the snippet at its old index within 5 s", () => {
    const list = [mk("a"), mk("b"), mk("c")];
    const r = removeAt(list, "b")!;
    expect(ids(r.list)).toEqual(["a", "c"]);
    const w = createUndoWindow(() => {});
    w.start(r.at);
    vi.advanceTimersByTime(UNDO_MS - 1);
    const back = w.undo();
    expect(back).not.toBeNull();
    expect(ids(restoreAt(r.list, back!))).toEqual(["a", "b", "c"]);
  });

  it("is final after 5 s", () => {
    const onExpire = vi.fn();
    const w = createUndoWindow(onExpire);
    w.start(removeAt([mk("a")], "a")!.at);
    vi.advanceTimersByTime(UNDO_MS);
    expect(onExpire).toHaveBeenCalledOnce();
    expect(w.undo()).toBeNull();
  });

  it("cannot be undone after dispose (page closed)", () => {
    const onExpire = vi.fn();
    const w = createUndoWindow(onExpire);
    w.start(removeAt([mk("a")], "a")!.at);
    w.dispose();
    vi.advanceTimersByTime(UNDO_MS * 2);
    expect(w.undo()).toBeNull();
    expect(onExpire).not.toHaveBeenCalled();
  });

  it("restore clamps the index to the list", () => {
    expect(ids(restoreAt([mk("a")], { snippet: mk("z"), index: 9 }))).toEqual(["a", "z"]);
  });
});

describe("reorder keeps pending edit", () => {
  it("applies the pending edit before moving", () => {
    const list = [mk("a"), mk("b"), mk("c")];
    const pending = mk("c", { text: "edited" });
    const out = reorderKeepingEdit(list, pending, "c", -2);
    expect(ids(out)).toEqual(["c", "a", "b"]);
    expect(out[0].text).toBe("edited");
  });
  it("an invalid pending edit is not applied", () => {
    const out = reorderKeepingEdit([mk("a"), mk("b")], mk("b", { text: "  " }), "b", -1);
    expect(ids(out)).toEqual(["b", "a"]);
    expect(out[0].text).toBe("text b");
  });
  it("matches moveSnippet with nothing pending", () => {
    const l = [mk("a"), mk("b")];
    expect(reorderKeepingEdit(l, null, "a", 1)).toEqual(moveSnippet(l, "a", 1));
  });
});

describe("name required and capped at 40", () => {
  it("requires a name and text", () => {
    expect(checkDraft(mk("a", { name: "  " })).name).toBeTruthy();
    expect(checkDraft(mk("a", { text: "\n " })).text).toBeTruthy();
    expect(checkDraft(mk("a"))).toEqual({});
  });
  it("caps the name at 40", () => {
    expect(checkDraft(mk("a", { name: "x".repeat(NAME_MAX) }))).toEqual({});
    expect(checkDraft(mk("a", { name: "x".repeat(NAME_MAX + 1) })).name).toBeTruthy();
  });
  it("upsert trims the name and replaces in place or adds on top", () => {
    const l = upsert([mk("a"), mk("b")], mk("b", { name: " B " }));
    expect(l[1].name).toBe("B");
    expect(ids(upsert(l, mk("n")))).toEqual(["n", "a", "b"]);
  });
});

describe("scope label", () => {
  it("shows the project name, else the last path part, else Global", () => {
    const projects = { "c:/x/app": { folder: "C:\\x\\app", name: "App" } };
    expect(scopeLabel(null, projects)).toBe("Global");
    expect(scopeLabel("C:\\x\\app\\", projects)).toBe("App");
    expect(scopeLabel("D:\\gone\\proj", projects)).toBe("proj");
  });
});

describe("search finds snippets section", () => {
  it("finds it by name, send/insert and project words", () => {
    for (const q of ["prompt snippets", "snippet insert", "send project"]) {
      const hits = matchSettings(q, ALL_ENTRIES);
      expect(ALL_ENTRIES.filter((e) => hits.includes(e.id)).some((e) => e.section === "snippets"), q).toBe(true);
    }
  });
});
