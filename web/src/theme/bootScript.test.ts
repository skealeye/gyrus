import { describe, expect, it } from "vitest";
import html from "../../index.html?raw";
import { THEME_CACHE_KEY } from "./settings";
import { STYLES_CACHE_KEY } from "../settings/styles";
import { MOTION_KEY } from "../ui/motion";

// The classic inline script in index.html's <head> that applies the cached look before the first paint
// (the module bundle, with bootVars, runs too late for that).
const match = html.match(/<script id="boot-look">([\s\S]*?)<\/script>/);
const code = match?.[1] ?? "";

function run(items: Record<string, string>, opts: { reduced?: boolean; throwing?: boolean } = {}) {
  const props: Record<string, string> = {};
  const attrs: Record<string, string> = {};
  const dataset: Record<string, string> = {};
  const documentElement = { style: { setProperty: (k: string, v: string) => { props[k] = v; } }, setAttribute: (k: string, v: string) => { attrs[k] = v; }, dataset };
  const localStorage = { getItem: (k: string) => { if (opts.throwing) throw new Error("denied"); return items[k] ?? null; } };
  const window = { matchMedia: () => ({ matches: !!opts.reduced }) };
  new Function("window", "document", "localStorage", code)(window, { documentElement }, localStorage);
  return { props, attrs, dataset };
}

describe("index.html boot script", () => {
  it("sits in <head> before the module bundle and any stylesheet", () => {
    expect(code).not.toBe("");
    const at = html.indexOf('<script id="boot-look">');
    expect(at).toBeGreaterThan(-1);
    expect(at).toBeLessThan(html.indexOf("</head>"));
    expect(at).toBeLessThan(html.indexOf('type="module"'));
    const link = html.indexOf('rel="stylesheet"');
    if (link >= 0) expect(at).toBeLessThan(link);
  });

  it("applies the cached theme variables, styles and motion", () => {
    const r = run({
      [THEME_CACHE_KEY]: JSON.stringify({ "--page": "#f6f8fa", "--well": "#eaeef2", color: "red", "--n": 3 }),
      [STYLES_CACHE_KEY]: JSON.stringify({ "data-frame": "thin", "data-corners": "square", "data-density": "bogus", onclick: "x" }),
      [MOTION_KEY]: "reduced",
    });
    expect(r.props).toEqual({ "--page": "#f6f8fa", "--well": "#eaeef2" }); // only --vars with string values
    expect(r.attrs).toEqual({ "data-frame": "thin", "data-corners": "square" }); // only known names and values
    expect(r.dataset.motion).toBe("reduced");
  });

  it("follows Windows for motion 'system' and defaults to on", () => {
    expect(run({ [MOTION_KEY]: "system" }, { reduced: true }).dataset.motion).toBe("reduced");
    expect(run({ [MOTION_KEY]: "system" }).dataset.motion).toBe("on");
    expect(run({}).dataset.motion).toBe("on");
  });

  it("never throws on a corrupt cache or unavailable storage", () => {
    expect(run({ [THEME_CACHE_KEY]: "{oops", [STYLES_CACHE_KEY]: "[1" }).props).toEqual({});
    expect(() => run({}, { throwing: true })).not.toThrow();
  });
});
