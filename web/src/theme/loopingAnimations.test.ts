import { describe, it, expect } from "vitest";

// Every stylesheet's text, keyed like "/src/tiles/Tile.css".
const sheets = import.meta.glob("/src/**/*.css", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

// What the compositor animates without a repaint. Anything else (box-shadow, a color, a size) is painted again on
// every frame for as long as the animation loops: the agent chip's box-shadow dot kept the renderer's compositor
// thread at about 99% of a core whenever an agent was running, which made typing and dragging lag (fixed in v1.0.39).
const CHEAP = new Set(["opacity", "transform"]);

const noComments = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, "");

/** Each @keyframes name with the properties its steps set. */
function keyframeProps(css: string): Map<string, Set<string>> {
  const out = new Map<string, Set<string>>();
  for (const m of css.matchAll(/@keyframes\s+([\w-]+)\s*\{/g)) {
    let depth = 1, end = m.index + m[0].length;
    while (depth > 0 && end < css.length) { const c = css[end++]; if (c === "{") depth++; else if (c === "}") depth--; }
    const props = new Set<string>();
    for (const step of css.slice(m.index + m[0].length, end - 1).matchAll(/\{([^{}]*)\}/g)) {
      for (const decl of step[1].split(";")) { const p = decl.split(":")[0].trim(); if (p) props.add(p); }
    }
    out.set(m[1], props);
  }
  return out;
}

/** An `animation:` value split into its layers (commas inside cubic-bezier() don't count). */
function layers(value: string): string[] {
  const out: string[] = [];
  let depth = 0, start = 0;
  [...value].forEach((c, i) => {
    if (c === "(") depth++; else if (c === ")") depth--;
    else if (c === "," && depth === 0) { out.push(value.slice(start, i)); start = i + 1; }
  });
  return [...out, value.slice(start)].map((l) => l.trim());
}

/** The keyframes name of every animation that never ends; a layer naming no known keyframes comes back whole. */
function looping(css: string, known: Set<string>): string[] {
  const out = new Set<string>();
  for (const m of css.matchAll(/(?<![\w-])animation\s*:\s*([^;}]+)/g)) {
    for (const layer of layers(m[1])) {
      if (/\binfinite\b/.test(layer)) out.add(layer.split(/\s+/).find((t) => known.has(t)) ?? layer);
    }
  }
  return [...out];
}

describe("looping animations", () => {
  // One text for all sheets: keyframes are sometimes defined in another file than the rule that runs them.
  const css = noComments(Object.values(sheets).join("\n"));
  const frames = keyframeProps(css);
  const loops = looping(css, new Set(frames.keys()));

  it("animate only what the compositor can (opacity and transform)", () => {
    const offenders = loops.flatMap((name) => {
      const props = frames.get(name);
      return props ? [...props].filter((p) => !CHEAP.has(p)).map((p) => `${name}: ${p}`) : [`${name}: no @keyframes`];
    });
    expect(offenders).toEqual([]);
  });

  it("are all declared with the animation shorthand (the only form this scan reads)", () => {
    expect(css).not.toMatch(/animation-(?:name|iteration-count)\s*:/);
  });

  it("scans real stylesheets (guard is not vacuous)", () => {
    expect(loops).toEqual(expect.arrayContaining(["agent-live", "ctl-wait", "cu-nudge", "tile-pulse", "cu-spin"]));
    expect(frames.get("tile-pulse")).toEqual(new Set(["opacity"]));
    expect(frames.get("agent-drop")).toEqual(new Set(["opacity", "transform"]));
  });
});
