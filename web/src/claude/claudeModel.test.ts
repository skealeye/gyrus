import { describe, it, expect } from "vitest";
import { CLAUDE_SETUP_URL, claudeMissing } from "./claudeModel";

describe("Claude Code is needed screen", () => {
  it("missing screen shows and retries", async () => {
    let found = false;
    const api = { claude_status: async () => ({ found, path: found ? "C:/x/claude.exe" : null }) };
    expect(await claudeMissing(api)).toBe(true); // the screen shows
    expect(await claudeMissing(api)).toBe(true); // Check again: still missing
    found = true;
    expect(await claudeMissing(api)).toBe(false); // Check again: found, the screen goes away
  });
  it("never blocks without the desktop api or when the query fails", async () => {
    expect(await claudeMissing(undefined)).toBe(false);
    expect(await claudeMissing({})).toBe(false);
    expect(await claudeMissing({ claude_status: async () => { throw new Error("x"); } })).toBe(false);
  });
  it("links to the setup page", () => {
    expect(CLAUDE_SETUP_URL).toBe("https://docs.claude.com/en/docs/claude-code/setup");
  });
});
