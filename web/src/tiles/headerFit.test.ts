import { describe, expect, it } from "vitest";
import { HIDE_ORDER, hiddenButtons } from "./headerFit";

const b = (id: string, w = 22) => ({ id, w });
const all = [b("pin"), b("mode", 52), b("popout"), b("satellite"), b("dismiss"), b("fullscreen"), b("minimize")];

describe("hiddenButtons", () => {
  it("hides nothing when everything fits", () => {
    // 100 fixed + 7 buttons (52 + 6 x 22 = 184) + 7 gaps of 6 = 326
    expect(hiddenButtons(326, 100, all, 6, 22)).toEqual([]);
  });
  it("hides in priority order and makes room for the ⋯ button", () => {
    // one px short: the pin goes, and ⋯ (22 + 6) has to fit too, so the mode switch goes as well
    expect(hiddenButtons(325, 100, all, 6, 22)).toEqual(["pin", "mode"]);
    expect(hiddenButtons(326 - 28, 100, all, 6, 22)).toEqual(["pin", "mode"]);
    expect(hiddenButtons(326 - 59, 100, all, 6, 22)).toEqual(["pin", "mode", "popout"]);
  });
  it("keeps full screen and minimize longest, and hides everything when even they don't fit", () => {
    expect(hiddenButtons(100 + 28 + 56, 100, all, 6, 22)).toEqual(["pin", "mode", "popout", "satellite", "dismiss"]);
    expect(hiddenButtons(50, 100, all, 6, 22)).toEqual(all.map((x) => x.id));
  });
  it("folds sleep after dismiss, before full screen and minimize", () => {
    expect(HIDE_ORDER.slice(-4)).toEqual(["dismiss", "sleep", "fullscreen", "minimize"]);
    const withSleep = [...all, b("sleep")];
    expect(hiddenButtons(100 + 3 * 28 + 28, 100, withSleep, 6, 22)).toEqual(["pin", "mode", "popout", "satellite", "dismiss"]);
  });
  it("follows HIDE_ORDER whatever order the buttons are given in", () => {
    expect(hiddenButtons(156, 100, [...all].reverse(), 6, 22)).toEqual(["pin", "mode", "popout", "satellite", "dismiss", "fullscreen"]);
    expect(HIDE_ORDER.slice(0, 6)).toEqual(["shot", "rec", "pin", "agents", "mode", "popout"]);
  });
  it("folds the agents chip early but not first: after the pin, before the mode switch", () => {
    const withAgents = [b("agents", 40), ...all];
    // 100 fixed + 8 buttons (40 + 52 + 6 x 22 = 224) + 8 gaps of 6 = 372
    expect(hiddenButtons(372, 100, withAgents, 6, 22)).toEqual([]);
    expect(hiddenButtons(371, 100, withAgents, 6, 22)).toEqual(["pin", "agents"]);
    expect(hiddenButtons(372 - 28 - 46 - 1, 100, withAgents, 6, 22)).toEqual(["pin", "agents", "mode"]);
  });
  it("HIDE_ORDER starts with shot, rec", () => {
    expect(HIDE_ORDER.slice(0, 2)).toEqual(["shot", "rec"]);
  });
  it("hiddenButtons hides shot first when one button must go", () => {
    const withCapture = [b("shot"), b("rec"), ...all];
    // 100 fixed + 9 buttons (52 + 8 x 22 = 228) + 9 gaps of 6 = 382; one short: shot goes, and with ⋯ the rec has to as well
    expect(hiddenButtons(382, 100, withCapture, 6, 22)).toEqual([]);
    expect(hiddenButtons(381, 100, [...withCapture].reverse(), 6, 22)).toEqual(["shot", "rec"]);
  });
  it("only counts the buttons this view has", () => {
    expect(hiddenButtons(100 + 28 * 2, 100, [b("satellite"), b("fullscreen")], 6, 22)).toEqual([]);
    expect(hiddenButtons(100 + 28 * 2 - 1, 100, [b("satellite"), b("fullscreen")], 6, 22)).toEqual(["satellite", "fullscreen"]); // ⋯ costs what it saves
  });
});
