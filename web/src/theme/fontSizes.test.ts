import { describe, it, expect } from "vitest";

const files = import.meta.glob(["/src/**/*.css", "/src/**/*.ts", "/src/**/*.tsx"], { query: "?raw", import: "default", eager: true }) as Record<string, string>;

// Interface text must scale with --text-scale: write calc(var(--text-scale) * 13px), never a bare length.
const LEN = String.raw`\d+(?:\.\d+)?(?:px|rem|em|pt|%|vw|vh)`;
const BARE = new RegExp(String.raw`(?:^|[\s:])${LEN}(?![\w-])`);
const SCALED = /calc\(var\(--text-scale\)\s*\*\s*[\d.]+(?:px|rem|em|pt)\)/g;
const KEYWORD = /^(?:xx-small|x-small|small|medium|large|x-large|xx-large|smaller|larger)$/;
const CSS_DECL = /font(?:-size)?\s*:[^;}]*/g;
// Inline styles: fontSize: 12 / fontSize: "12px" / font: "12px ..." (xterm's own option and theme data are exempt).
const TS_DECL = /\bfontSize\s*:\s*(?:\d|["'`]\s*\d)|\bfont\s*:\s*["'`][^"'`]*\d+px/g;
const TS_EXEMPT = ["/src/theme/", "/src/TerminalPane.tsx"];

function offenders(path: string, text: string): string[] {
  const out: string[] = [];
  const isCss = path.endsWith(".css");
  text.split("\n").forEach((line, i) => {
    if (isCss) {
      for (const decl of line.replace(/\/\*.*?\*\//g, "").match(CSS_DECL) ?? []) {
        const rest = decl.replace(SCALED, "").replace(/^font(?:-size)?\s*:/, " ");
        const isSize = decl.startsWith("font-size");
        if (BARE.test(rest) || (isSize && KEYWORD.test(rest.trim()))) out.push(`${path}:${i + 1}: ${decl.trim()}`);
      }
    } else if (!/\.test\.tsx?$/.test(path) && !TS_EXEMPT.some((e) => path.startsWith(e))) {
      for (const m of line.matchAll(TS_DECL)) out.push(`${path}:${i + 1}: ${m[0]}`);
    }
  });
  return out;
}

describe("interface font sizes scale", () => {
  it("no bare font sizes in CSS or inline styles", () => {
    expect(Object.entries(files).flatMap(([p, t]) => offenders(p, t))).toEqual([]);
  });
  it("scans real files (guard is not vacuous)", () => {
    expect(Object.keys(files)).toContain("/src/index.css");
    expect(Object.keys(files)).toContain("/src/App.tsx");
    expect(Object.values(files).join("\n")).toContain("--text-scale");
  });
  it("catches injected offenders and accepts scaled sizes", () => {
    expect(offenders("/src/x.css", ".a { font-size: 12px; }")).toHaveLength(1);
    expect(offenders("/src/x.css", ".a { font: 700 12px var(--font-ui); }")).toHaveLength(1);
    expect(offenders("/src/x.css", ".a { font-size: 80%; }")).toHaveLength(1);
    expect(offenders("/src/x.css", ".a { font-size: larger; }")).toHaveLength(1);
    expect(offenders("/src/x.css", ".a { font-size: calc(var(--text-scale) * 12px); font: inherit; }")).toEqual([]);
    expect(offenders("/src/x.tsx", "<div style={{ fontSize: 12 }} />")).toHaveLength(1);
    expect(offenders("/src/x.tsx", '<div style={{ fontSize: "12px" }} />')).toHaveLength(1);
    expect(offenders("/src/x.tsx", '<div style={{ font: "12px Arial" }} />')).toHaveLength(1);
    expect(offenders("/src/x.tsx", '<div style={{ fontSize: "calc(var(--text-scale) * 12px)" }} />')).toEqual([]);
  });
});
