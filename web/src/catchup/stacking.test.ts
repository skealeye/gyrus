import { describe, expect, it } from "vitest";
import catchup from "./catchup.css?raw";
import menu from "../tiles/TileMenu.css?raw";
import tile from "../tiles/Tile.css?raw";
import toast from "../ui/Toast.css?raw";

/** The z-index of the first rule whose selector ends with `sel`. */
const z = (css: string, sel: string) => {
  const at = css.indexOf(`${sel} {`);
  const body = at >= 0 ? css.slice(at, css.indexOf("}", at)) : "";
  return Number(/z-index:\s*(\d+)/.exec(body)?.[1]);
};

// A tile's right-click menu left open must not float over Catch up, where "Close session" would close a session
// hidden behind the overlay. (Opening Catch up also closes it; this is the belt to that brace.)
describe("Catch up stacking", () => {
  const overlay = z(catchup, ".cu-back");
  const tileMenu = z(menu, ".tile-menu");
  it("sits above tile menus", () => expect(overlay).toBeGreaterThan(tileMenu));
  it("tile menus still sit above a full-screen tile", () => expect(tileMenu).toBeGreaterThan(z(tile, '.tile[data-view="fullscreen"]')));
  it("stays below the toast", () => expect(overlay).toBeLessThan(z(toast, ".toast")));
});
