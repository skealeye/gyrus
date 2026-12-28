import { describe, expect, it } from "vitest";
import { findCellLinks, findLinks, isWebLink, linkMenuItems, type Cell } from "./terminalLinks";

const row = (s: string): Cell[] => [...s].map((ch) => ({ chars: ch === " " ? "" : ch, width: 1 }));

describe("findCellLinks", () => {
  it("places links on 1-based, end-inclusive columns", () => {
    expect(findCellLinks(row("go C:\\a\\b now"))).toEqual([{ text: "C:\\a\\b", startX: 4, endX: 9 }]);
  });

  it("accounts for wide characters before the link", () => {
    const cells: Cell[] = [{ chars: "界", width: 2 }, { chars: "", width: 0 }, ...row(" https://x.io")];
    expect(findCellLinks(cells)).toEqual([{ text: "https://x.io", startX: 4, endX: 15 }]);
  });
});

const texts = (line: string) => findLinks(line).map((l) => l.text);

describe("findLinks", () => {
  it("finds URLs with their offsets", () => {
    const line = "see https://example.com/a?b=1#c now";
    expect(findLinks(line)).toEqual([{ text: "https://example.com/a?b=1#c", start: 4, end: 31 }]);
    expect(line.slice(4, 31)).toBe("https://example.com/a?b=1#c");
    expect(texts("http://localhost:5173/x")).toEqual(["http://localhost:5173/x"]);
  });

  it("finds drive paths with either slash", () => {
    expect(texts(String.raw`Saved to Y:\family-test\inbox\ and C:/Users/me/file.png`)).toEqual([String.raw`Y:\family-test\inbox\ `.trim(), "C:/Users/me/file.png"]);
  });

  it("keeps :line and :line:col suffixes", () => {
    expect(texts(String.raw`at C:\src\app.ts:12:5 and D:\Git\x.py:40`)).toEqual([String.raw`C:\src\app.ts:12:5`, String.raw`D:\Git\x.py:40`]);
  });

  it("trims trailing punctuation and surrounding brackets/quotes", () => {
    expect(texts("(see https://example.com/page).")).toEqual(["https://example.com/page"]);
    expect(texts(String.raw`Open 'C:\a\b.txt', then "D:\c\d".`)).toEqual([String.raw`C:\a\b.txt`, String.raw`D:\c\d`]);
    expect(texts("[link](https://x.io/y)")).toEqual(["https://x.io/y"]);
    expect(texts(String.raw`file C:\a\b.py:12.`)).toEqual([String.raw`C:\a\b.py:12`]);
  });

  it("stops at whitespace (paths with spaces are only found up to the space)", () => {
    expect(texts(String.raw`C:\Program Files\x`)).toEqual([String.raw`C:\Program`]);
  });

  it("ignores things that aren't links", () => {
    expect(texts("ratio 3:2, time 10:30, https:// alone, abc:\\x")).toEqual([]);
    expect(texts("ftp://x.y javascript:alert(1)")).toEqual([]);
  });
});

describe("linkMenuItems", () => {
  const ids = (kind: Parameters<typeof linkMenuItems>[0]) => linkMenuItems(kind).map((i) => `${i.id}:${i.label}`);

  it("offers Open and Copy link for a URL, with no folder item", () => {
    expect(ids("url")).toEqual(["open:Open", "copy-link:Copy link"]);
  });

  it("offers Open, Go to folder and Copy path for a file or a folder", () => {
    expect(ids("file")).toEqual(["open:Open", "reveal:Go to folder", "copy-path:Copy path"]);
    expect(ids("folder")).toEqual(["open:Open", "reveal:Go to folder", "copy-path:Copy path"]);
  });

  it("offers nothing that works for a missing path", () => {
    expect(linkMenuItems("missing").every((i) => i.disabled)).toBe(true);
  });
});

describe("isWebLink", () => {
  it("is true only for http(s) URLs", () => {
    expect(isWebLink("https://x.io")).toBe(true);
    expect(isWebLink(" HTTP://x.io/a ")).toBe(true);
    expect(isWebLink("file:///C:/a")).toBe(false);
    expect(isWebLink("C:\\a\\b.py:3")).toBe(false);
    expect(isWebLink("javascript:alert(1)")).toBe(false);
  });
});
