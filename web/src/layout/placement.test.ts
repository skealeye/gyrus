import { describe, expect, it } from "vitest";
import { close, empty, fit, fitZones, focus, land, onField, place, promote, toSideline, type Placement } from "./placement";

const mk = (slots: (number | null)[], extra: Partial<Placement> = {}): Placement => ({ ...empty(), slots, ...extra });

describe("promote", () => {
  it("uses the first empty slot", () => {
    const r = promote(mk([1, null, null]), 9, 3, "auto");
    expect(r.p.slots).toEqual([1, 9, null]);
    expect(r.refused).toBeUndefined();
  });
  it("evicts the session used longest ago on a full field", () => {
    const p = mk([1, 2, 3], { lastFocus: { 1: 5, 2: 1, 3: 9 } });
    expect(promote(p, 9, 3, "auto").p.slots).toEqual([1, 9, 3]);
  });
  it("never evicts a pinned or the focused session", () => {
    const p = mk([1, 2, 3], { lastFocus: { 1: 1, 2: 2, 3: 9 }, pinned: new Set([1, 2]) });
    expect(promote(p, 9, 3, "auto").p.slots).toEqual([1, 2, 9]);
    const q = mk([1, 2], { lastFocus: { 1: 1, 2: 9 }, pinned: new Set([1]) });
    // only the focused one is unpinned: it is still the last resort
    expect(promote(q, 9, 2, "auto").p.slots).toEqual([1, 9]);
    const r = mk([1, 2, 3], { lastFocus: { 1: 1, 2: 2, 3: 9 }, pinned: new Set([1]) });
    expect(promote(r, 9, 3, "auto").p.slots).toEqual([1, 9, 3]);
  });
  it("refuses when everything is pinned", () => {
    const r = promote(mk([1, 2], { pinned: new Set([1, 2]) }), 9, 2, "auto");
    expect(r.refused).toBeTruthy();
    expect(r.p.slots).toEqual([1, 2]);
  });
  it("manual mode refuses on a full field but still fills empty slots", () => {
    expect(promote(mk([1, 2]), 9, 2, "manual").refused).toBeTruthy();
    expect(promote(mk([1, null]), 9, 2, "manual").p.slots).toEqual([1, 9]);
  });
  it("focuses a session already on the field", () => {
    const r = promote(mk([1, 2], { lastFocus: { 1: 1, 2: 2 } }), 1, 2, "auto");
    expect(r.p.slots).toEqual([1, 2]);
    expect(r.p.lastFocus[1]).toBeGreaterThan(r.p.lastFocus[2]);
  });
  it("never drops sessions when slotCount is below the current slot count", () => {
    const p = mk([1, 2, null, 4]);
    const r = promote(p, 9, 2, "auto");
    expect(r.p.slots).toHaveLength(4);
    for (const k of [1, 2, 4]) expect(r.p.slots).toContain(k);
    expect(r.p.slots).toContain(9);
    expect(land(p, 8, 2, "auto").p.slots).toEqual([1, 2, 8, 4]);
  });
  it("does not mutate its input", () => {
    const p = mk([1, null]);
    promote(p, 9, 2, "auto");
    expect(p.slots).toEqual([1, null]);
  });
});

describe("place", () => {
  it("swaps field to field", () => {
    expect(place(mk([1, 2, null]), 1, 1).p.slots).toEqual([2, 1, null]);
  });
  it("moves to an empty slot", () => {
    expect(place(mk([1, null]), 1, 1).p.slots).toEqual([null, 1]);
  });
  it("from the sideline onto an occupied slot sends the occupant to the sideline and unpins it", () => {
    const r = place(mk([1, 2], { pinned: new Set([2]) }), 9, 1);
    expect(r.p.slots).toEqual([1, 9]);
    expect(r.p.pinned.has(2)).toBe(false);
    expect(onField(r.p, 2)).toBe(false);
  });
  it("onto its own slot does nothing", () => {
    const p = mk([1, 2]);
    expect(place(p, 1, 0).p).toBe(p);
  });
});

describe("toSideline / close / focus", () => {
  it("toSideline empties the slot and unpins", () => {
    const r = toSideline(mk([1, 2], { pinned: new Set([1]) }), 1);
    expect(r.p.slots).toEqual([null, 2]);
    expect(r.p.pinned.has(1)).toBe(false);
  });
  it("close leaves the slot empty", () => {
    expect(close(mk([1, 2, 3]), 2).p.slots).toEqual([1, null, 3]);
  });
  it("focus raises lastFocus above all others", () => {
    expect(focus(mk([1, 2], { lastFocus: { 1: 4, 2: 7 } }), 1).p.lastFocus[1]).toBeGreaterThan(7);
  });
});

describe("fit", () => {
  it("moves sessions from removed slots into free slots first", () => {
    const r = fit(mk([1, null, 3, 4]), 2);
    expect(r.p.slots).toEqual([1, 3]);
    expect(r.p.bumped).toEqual([4]);
  });
  it("4 -> 2 -> 4 restores bumped sessions to their old slots", () => {
    const p2 = fit(mk([1, 2, 3, 4]), 2).p;
    expect(p2.slots).toEqual([1, 2]);
    expect(p2.bumped).toEqual([3, 4]);
    const back = fit(p2, 4).p;
    expect(back.slots).toEqual([1, 2, 3, 4]);
    expect(back.bumped).toEqual([]);
  });
  it("a bumped session goes to the first free slot when its old one is taken", () => {
    const p2 = fit(mk([1, 2, 3, 4]), 2).p;
    const taken = promote(close(p2, 1).p, 7, 2, "auto").p; // 7 takes slot 0
    expect(fit(taken, 4).p.slots).toEqual([7, 2, 3, 4]);
  });
  it("a bumped session the user placed elsewhere is no longer bumped", () => {
    const p2 = fit(mk([1, 2, 3, 4]), 2).p;
    const moved = place(p2, 3, 1).p; // 3 replaces 2
    expect(moved.bumped).toEqual([4]);
    const back = fit(moved, 4).p;
    expect(back.slots.filter((k) => k === 3)).toHaveLength(1);
    expect(back.slots).toContain(4);
  });
  it("a closed bumped session is dropped", () => {
    expect(close(fit(mk([1, 2, 3]), 2).p, 3).p.bumped).toEqual([]);
  });
  it("shrinking twice (4 -> 3 -> 2) then growing restores both bumped sessions", () => {
    const p3 = fit(mk([1, 2, 3, 4]), 3).p;
    const p2 = fit(p3, 2).p;
    expect(p2.slots).toEqual([1, 2]);
    expect([...p2.bumped].sort()).toEqual([3, 4]);
    expect(fit(p2, 4).p.slots).toEqual([1, 2, 3, 4]);
  });
  it("a bumped session keeps its pin and returns pinned", () => {
    // pinned sessions leave last, so pin all three: the one in the removed slot still has to go
    const p2 = fit(mk([1, 2, 3], { pinned: new Set([1, 2, 3]) }), 2).p;
    expect(p2.bumped).toEqual([3]);
    expect(p2.pinned.has(3)).toBe(true);
    const back = fit(p2, 3).p;
    expect(back.slots).toEqual([1, 2, 3]);
    expect(back.pinned.has(3)).toBe(true);
  });
  it("shrinking sends the least recently used to the sideline, not the focused session", () => {
    // 4 (in a removed slot) has the keyboard: it stays and moves into the slot 2 left
    const r = fit(mk([1, 2, 3, 4], { lastFocus: { 1: 3, 2: 1, 3: 2, 4: 9 } }), 2).p;
    expect(r.slots).toEqual([1, 4]);
    expect(r.bumped).toEqual([2, 3]);
    expect(r.bumpedSlot).toEqual({ 2: 1, 3: 2 });
  });
  it("shrinking keeps pinned sessions on the field before the focused one", () => {
    const r = fit(mk([1, 2, 3, 4], { lastFocus: { 1: 9 }, pinned: new Set([4]) }), 2).p;
    expect(r.slots).toEqual([1, 4]);
    expect(fit(mk([1, 2, 3], { lastFocus: { 1: 9 }, pinned: new Set([2, 3]) }), 2).p.slots).toEqual([3, 2]);
  });
  it("shrinking never bumps a protected session (the popped-out / full-screen tile)", () => {
    const p = mk([1, 2, 3, 4], { lastFocus: { 1: 5, 2: 6, 3: 7 }, pinned: new Set([2]) });
    const r = fit(p, 2, [4]).p;
    expect(r.slots).toEqual([4, 2]);
    expect(r.bumped).toEqual([1, 3]);
  });
  it("with more protected sessions than slots, the most recently used protected one stays", () => {
    const r = fit(mk([1, 2, 3], { lastFocus: { 1: 9, 3: 2 } }), 1, [2, 3]).p;
    expect(r.slots).toEqual([3]);
    expect(r.bumped).toEqual([1, 2]);
  });
  it("growing returns every bumped session whose old slot is free before filling the rest", () => {
    // A (10) was bumped from slot 5, B (11) from slot 2: A must not take B's old slot
    const p = mk([1, 7, null], { bumped: [10, 11], bumpedSlot: { 10: 5, 11: 2 } });
    const r = fit(p, 4).p;
    expect(r.slots).toEqual([1, 7, 11, 10]);
    expect(r.bumped).toEqual([]);
  });
  it("pads slots when the count grows", () => {
    expect(fit(mk([1]), 3).p.slots).toEqual([1, null, null]);
  });
});

describe("land", () => {
  it("prefers the preferred slot when empty", () => {
    expect(land(mk([1, null, null]), 9, 3, "auto", 2).p.slots).toEqual([1, null, 9]);
  });
  it("falls back to promote when the preferred slot is taken", () => {
    expect(land(mk([1, null, 3]), 9, 3, "auto", 0).p.slots).toEqual([1, 9, 3]);
  });
  it("falls back to promote when the preferred slot is out of range", () => {
    expect(land(mk([1, null]), 9, 2, "auto", 7).p.slots).toEqual([1, 9]);
  });
  it("in manual mode with a full field stays on the sideline with a message", () => {
    const r = land(mk([1, 2]), 9, 2, "manual");
    expect(r.p.slots).toEqual([1, 2]);
    expect(r.refused).toBeTruthy();
  });
});

describe("fitZones (slots too small for a tile)", () => {
  it("sends sessions in too-small slots to the sideline, remembered with their slot, pins kept", () => {
    const p = mk([1, 2, 3, 4], { pinned: new Set([2]), lastFocus: { 2: 9 } });
    const r = fitZones(p, [true, false, true, false]).p;
    expect(r.slots).toEqual([1, null, 3, null]);
    expect(r.bumped).toEqual([2, 4]);
    expect(r.bumpedSlot).toEqual({ 2: 1, 4: 3 });
    expect(r.squeezed).toEqual([2, 4]);
    expect(r.tooSmall).toEqual([1, 3]);
    expect(r.pinned.has(2)).toBe(true); // pinned and focused sessions are not exempt
  });
  it("returns them to their own slot when it is big enough again", () => {
    const p = fitZones(mk([1, 2, 3, 4]), [false, false, false, false]).p;
    expect(p.slots).toEqual([null, null, null, null]);
    const back = fitZones(p, [true, true, true, true]).p;
    expect(back.slots).toEqual([1, 2, 3, 4]);
    expect(back.bumped).toEqual([]);
    expect(back.squeezed).toEqual([]);
    expect(back.tooSmall).toEqual([]);
  });
  it("never bumps a protected session (popped out / full screen)", () => {
    const r = fitZones(mk([1, 2]), [false, false], [2]).p;
    expect(r.slots).toEqual([null, 2]);
    expect(r.bumped).toEqual([1]);
  });
  it("returns the same placement when nothing changes", () => {
    const p = fitZones(mk([1, null]), [true, false]).p;
    expect(fitZones(p, [true, false]).p).toBe(p);
  });
  it("does not pull in sessions bumped for other reasons (a closed slot stays empty)", () => {
    const p = mk([1, null], { bumped: [7], bumpedSlot: { 7: 1 } });
    expect(fitZones(p, [true, true]).p.slots).toEqual([1, null]);
  });
  it("a squeezed session whose slot was taken meanwhile stays on the sideline", () => {
    const p = { ...fitZones(mk([1, 2]), [true, false]).p };
    const q = { ...p, slots: [1, 9], tooSmall: [] }; // e.g. a drop onto the slot after it grew back
    expect(fitZones(q, [true, true]).p.slots).toEqual([1, 9]);
  });
  it("promote and land skip too-small slots", () => {
    const p = fitZones(mk([1, null, null]), [true, false, true]).p;
    expect(promote(p, 9, 3, "auto").p.slots).toEqual([1, null, 9]);
    expect(land(p, 9, 3, "auto", 1).p.slots).toEqual([1, null, 9]);
  });
  it("auto swap-out evicts only from usable slots, and refuses when no slot is usable", () => {
    const p = fitZones(mk([1, 2, 3], { lastFocus: { 1: 1, 2: 5, 3: 9 } }), [true, true, false]).p;
    expect(promote(p, 9, 3, "auto").p.slots).toEqual([9, 2, null]);
    const none = fitZones(mk([1, 2]), [false, false]).p;
    const r = promote(none, 9, 2, "auto");
    expect(r.refused).toMatch(/too small/);
    expect(r.p).toBe(none);
  });
  it("fit's returning sessions skip too-small slots", () => {
    const p = { ...mk([1, null, null], { bumped: [5], bumpedSlot: { 5: 4 } }), tooSmall: [1] };
    expect(fit(p, 3).p.slots).toEqual([1, null, 5]);
  });
  it("forgets a squeezed session that is placed, minimized or closed", () => {
    const p = fitZones(mk([1, 2]), [true, false]).p;
    const q = promote(p, 2, 2, "auto").p; // a chip click: it swaps into the one usable slot
    expect(q.slots).toEqual([2, null]);
    expect(q.squeezed).toEqual([]);
    expect(q.bumped).toEqual([]); // swap-out sends 1 to the sideline as a plain eviction
    expect(close(p, 2).p.squeezed).toEqual([]);
    expect(toSideline(p, 2).p.squeezed).toEqual([]);
  });
});
