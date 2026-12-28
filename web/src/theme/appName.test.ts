import { describe, it, expect } from "vitest";
import indexHtml from "../../index.html?raw";

// The app is called Gyrus (JY-rus). "Codemander" and "Mainframe" are its old names: they must not appear as text a user
// can read. This scans source outside tests for either word, after dropping comments. ALLOWED lists the files that
// may keep one, each with its reason.
const files = import.meta.glob(["/src/**/*.ts", "/src/**/*.tsx"], {
  query: "?raw", import: "default", eager: true,
}) as Record<string, string>;

const ALLOWED: string[] = [];

function stripComments(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'])\/\/.*$/gm, "$1");
}

describe("the old app names are not user-visible", () => {
  it("no string or JSX text in web/src says Codemander or Mainframe", () => {
    const offenders: string[] = [];
    for (const [path, text] of Object.entries(files)) {
      if (/\.test\.tsx?$/.test(path) || ALLOWED.includes(path)) continue;
      stripComments(text).split("\n").forEach((line, i) => {
        if (/Codemander|Mainframe/.test(line)) offenders.push(`${path}:${i + 1}: ${line.trim()}`);
      });
    }
    expect(offenders).toEqual([]);
  });

  it("the page title is Gyrus", () => {
    expect(indexHtml).toMatch(/<title>Gyrus<\/title>/);
    expect(indexHtml).not.toMatch(/Codemander|Mainframe/);
  });
});
