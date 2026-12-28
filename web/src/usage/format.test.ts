import { describe, expect, it } from "vitest";
import { formatTokens, meterView, resetsLabel } from "./format";

const NOW = 1_800_000_000;

describe("meterView", () => {
  it("warns above 80 only", () => {
    expect(meterView({ pct: 80, resets_at: NOW + 3600 }, NOW, NOW).warn).toBe(false);
    expect(meterView({ pct: 81, resets_at: NOW + 3600 }, NOW, NOW).warn).toBe(true);
  });
  it("shows a percentage label and value", () => {
    const v = meterView({ pct: 62.4, resets_at: NOW + 3600 }, NOW, NOW);
    expect(v).toMatchObject({ pct: 62.4, label: "62%", reset: false, stale: false });
  });
  it("past resets_at is reset: no percentage", () => {
    const v = meterView({ pct: 90, resets_at: NOW - 1 }, NOW, NOW);
    expect(v).toMatchObject({ pct: null, label: "reset", reset: true, warn: false });
  });
  it("is stale after 10 minutes", () => {
    expect(meterView({ pct: 5, resets_at: NOW + 3600 }, NOW - 11 * 60, NOW).stale).toBe(true);
    expect(meterView({ pct: 5, resets_at: NOW + 3600 }, NOW - 9 * 60, NOW).stale).toBe(false);
    expect(meterView({ pct: 5, resets_at: NOW + 3600 }, NOW - 11 * 60, NOW).asOf).toContain("11 min ago");
  });
  it("null window shows a dash, never 0%", () => {
    expect(meterView(null, NOW, NOW)).toMatchObject({ pct: null, label: "—", warn: false, reset: false });
    expect(meterView(null, null, NOW).label).toBe("—");
  });
  it("malformed pct shows a dash", () => {
    expect(meterView({ pct: "x" as unknown as number, resets_at: NOW + 5 }, NOW, NOW).label).toBe("—");
  });
});

describe("resetsLabel", () => {
  it("under 24h is relative", () => {
    expect(resetsLabel(NOW + 2 * 3600 + 14 * 60 + 5, NOW)).toBe("resets in 2h 14m");
    expect(resetsLabel(NOW + 14 * 60, NOW)).toBe("resets in 14m");
  });
  it("24h or more is a weekday and hour", () => {
    const t = new Date(2026, 9, 30, 9, 0, 0); // Fri 30 Oct 2026, local
    const now = t.getTime() / 1000 - 3 * 86400;
    expect(resetsLabel(t.getTime() / 1000, now)).toBe("resets Fri 9 AM");
    const u = new Date(2026, 9, 30, 15, 30, 0);
    expect(resetsLabel(u.getTime() / 1000, u.getTime() / 1000 - 2 * 86400)).toBe("resets Fri 3:30 PM");
  });
  it("missing or past is empty", () => {
    expect(resetsLabel(null, NOW)).toBe("");
    expect(resetsLabel(NOW - 5, NOW)).toBe("");
  });
});

describe("formatTokens", () => {
  it("formats", () => {
    expect(formatTokens(950)).toBe("950");
    expect(formatTokens(58_200)).toBe("58.2k");
    expect(formatTokens(1_250_000)).toBe("1.25M");
  });
});
