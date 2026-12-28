import { describe, it, expect } from "vitest";

// Every source file's text, keyed like "/src/tiles/Tile.css".
const files = import.meta.glob(["/src/**/*.css", "/src/**/*.ts", "/src/**/*.tsx"], {
  query: "?raw", import: "default", eager: true,
}) as Record<string, string>;

const NAMED = "white|black|red|green|blue|gray|grey|yellow|orange|purple|pink|silver|navy|teal|lime|aqua|maroon|olive|fuchsia";
const COLOR = new RegExp([
  String.raw`#[0-9a-fA-F]{3,8}\b`,
  String.raw`\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(`,
  // a named color as a value: after a color-ish property, or as a color-mix() argument
  String.raw`\b(?:color|background(?:-color)?|border(?:-[a-z]+)*|outline(?:-color)?|fill|stroke|caret-color)\s*:\s*(?:[\w-]+\s+)*(?:${NAMED})\b(?![-\w(])`,
  String.raw`color-mix\([^;]*?(?<![-\w])(?:${NAMED})(?![-\w(])`,
].join("|"), "g");
// Theme data and project-swatch data are the only places colors may be literals.
const EXEMPT = ["/src/theme/", "/src/theme.css", "/src/tiles/tileModel.ts"];

describe("no color literals outside the theme", () => {
  it("every color comes from the theme variables", () => {
    const offenders: string[] = [];
    for (const [path, text] of Object.entries(files)) {
      if (/\.test\.tsx?$/.test(path) || EXEMPT.some((e) => path.startsWith(e))) continue;
      text.split("\n").forEach((line, i) => {
        for (const m of line.matchAll(COLOR)) offenders.push(`${path}:${i + 1}: ${m[0]}`);
      });
    }
    expect(offenders).toEqual([]);
  });

  it("scans real files (guard is not vacuous)", () => {
    expect(Object.keys(files).length).toBeGreaterThan(20);
    expect(Object.keys(files)).toContain("/src/index.css");
  });
});
