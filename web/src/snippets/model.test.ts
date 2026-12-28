import { describe, expect, it } from "vitest";
import { SEED_SNIPPET, canSend, moveSnippet, newSnippet, seedPatch, snippetPayload, snippetsFor, type Snippet } from "./model";
import { DEFAULT_SETTINGS, readSettings } from "../theme/settings";
import type { SessionStatus } from "../net/hubClient";

const sn = (id: string, project: string | null = null, over: Partial<Snippet> = {}): Snippet =>
  ({ id, name: id, text: "do " + id, mode: "send", project, ...over });
const st = (state: SessionStatus["state"]): SessionStatus => ({ state, since: 0, message: "", ended: false });

describe("snippets", () => {
  it("scope by folder", () => {
    const all = [sn("g1"), sn("a1", "C:\\Work\\A"), sn("b1", "C:\\Work\\B"), sn("a2", "c:/work/a/")];
    expect(snippetsFor(all, "C:\\Work\\A").map((s) => s.id)).toEqual(["a1", "a2", "g1"]);
    expect(snippetsFor(all, "C:\\Gone").map((s) => s.id)).toEqual(["g1"]);
    expect(snippetsFor(all, null).map((s) => s.id)).toEqual(["g1"]);
  });
  it("insert never submits", () => {
    expect(snippetPayload(sn("x", null, { mode: "insert", text: "a\nb" })).submit).toBeNull();
    expect(snippetPayload(sn("x", null, { mode: "insert", text: "a\nb" })).body).toContain("\x1b[200~");
  });
  it("send submits once", () => {
    expect(snippetPayload(sn("x", null, { text: "go" }))).toEqual({ body: "go", submit: "\r" });
  });
  it("no send on permission", () => {
    expect(canSend(st("permission"), true)).toBe(false);
    expect(canSend(st("your_turn"), false)).toBe(false);
    expect(canSend(st("your_turn"), true)).toBe(true);
    expect(canSend(null, true)).toBe(true);
  });
  it("no send while starting (the folder-trust dialog can be up)", () => {
    expect(canSend(st("starting"), true)).toBe(false);
  });
  it("seed once", () => {
    const p = seedPatch(DEFAULT_SETTINGS)!;
    expect(p.snippetsSeeded).toBe(true);
    expect(p.snippets![0]).toEqual(SEED_SNIPPET);
    expect(SEED_SNIPPET).toMatchObject({ name: "Run tests", text: "Run the tests and fix failures", mode: "send", project: null });
    expect(seedPatch({ ...DEFAULT_SETTINGS, ...p } as typeof DEFAULT_SETTINGS)).toBeNull();
    const kept = seedPatch({ snippets: [sn("mine"), SEED_SNIPPET], snippetsSeeded: false })!;
    expect(kept.snippets!.filter((s) => s.id === SEED_SNIPPET.id)).toHaveLength(1);
  });
  it("readSettings drops bad snippets", () => {
    const good = sn("ok", null, { name: " Fine " });
    const raw = [good, sn("ok"), { ...sn("e1"), name: "  " }, { ...sn("e2"), name: "x".repeat(41) }, { ...sn("e3"), text: " " },
      { ...sn("e4"), mode: "run" }, { ...sn("e5"), project: 3 }, { ...sn("e6"), id: 7 }, null, "x", sn("last", "C:\\p")];
    const out = readSettings({ snippets: raw }).snippets;
    expect(out.map((s) => s.id)).toEqual(["ok", "last"]);
    expect(out[0].name).toBe("Fine");
    expect(readSettings({ snippets: [{ ...sn("emp"), project: "" }] }).snippets[0].project).toBeNull();
    expect(readSettings({ snippets: "no" }).snippets).toEqual([]);
    expect(readSettings({}).snippetsSeeded).toBe(false);
  });
  it("move clamps", () => {
    const l = [sn("a"), sn("b"), sn("c")];
    const ids = (x: Snippet[]) => x.map((s) => s.id).join("");
    expect(ids(moveSnippet(l, "a", -1))).toBe("abc");
    expect(ids(moveSnippet(l, "c", 1))).toBe("abc");
    expect(ids(moveSnippet(l, "a", 1))).toBe("bac");
    expect(ids(moveSnippet(l, "a", 9))).toBe("bca");
    expect(ids(moveSnippet(l, "zz", 1))).toBe("abc");
    expect(newSnippet().id).not.toBe(newSnippet().id);
  });
});
