import { describe, expect, it } from "vitest";
import type { SessionControls, SessionStats } from "../net/hubClient";
import {
  currentModel, EFFORTS, effortLabel, MODEL_TOP, MODELS, modelShown, OLDER_MODELS, pendingLabel, pendingWhy, remoteTarget, satelliteLabel, sameChoice, fittingDetail, statsLine, statsTooltip,
  verboseChange, verboseShown, VERBOSE_HINT,
} from "./controlsModel";

const EMPTY: SessionStats = {
  model_id: null, model_name: null, effort: null, tokens_in: null, tokens_out: null, context_pct: null, cost_usd: null, share_5h: null,
};
const FULL: SessionStats = {
  model_id: "claude-opus-5-5", model_name: "Opus 5.5", effort: "high", tokens_in: 58200, tokens_out: 9400, context_pct: 34,
  cost_usd: 1.234, share_5h: 3,
};
const ctl = (c: Partial<SessionControls> = {}): SessionControls => ({ pending: {}, waiting: null, restarting: false, remote: false, verbose: false, ...c });

describe("lists", () => {
  it("has the /model picker's 14 entries (v2.1.326), the first 5 on top, and five effort levels", () => {
    expect(MODELS.map((m) => m.label)).toEqual([
      "Default (recommended)", "Opus 5.5", "Fable 5.2", "Sonnet 5.5", "Haiku 5.5",
      "Fable 5.1", "Haiku 4.5", "Sonnet 5", "Opus 5", "Fable 5", "Opus 4.8", "Opus 4.7", "Opus 4.6", "Sonnet 4.6",
    ]);
    expect(MODELS.every((m) => m.value === m.label)).toBe(true);
    expect(MODEL_TOP).toBe(5);
    expect(OLDER_MODELS).toBe("Older models");
    expect(EFFORTS).toEqual(["low", "medium", "high", "xhigh", "max"]);
  });
});

describe("currentModel", () => {
  it("maps the display name, else the model id, to a picker label", () => {
    expect(currentModel(FULL)).toBe("Opus 5.5");
    expect(currentModel({ ...EMPTY, model_name: "Fable 5.1" })).toBe("Fable 5.1");
    expect(currentModel({ ...EMPTY, model_id: "claude-fable-5-1" })).toBe("Fable 5.1");
    expect(currentModel({ ...EMPTY, model_id: "claude-fable-5-2" })).toBe("Fable 5.2");
    expect(currentModel({ ...EMPTY, model_id: "claude-sonnet-5" })).toBe("Sonnet 5");
    expect(currentModel({ ...EMPTY, model_id: "claude-haiku-4-5-20251001" })).toBe("Haiku 4.5");
    expect(currentModel({ ...EMPTY, model_id: "claude-opus-4-8[1m]" })).toBe("Opus 4.8");
    expect(currentModel({ ...EMPTY, model_id: "claude-opus-5-20260101" })).toBe("Opus 5");
  });
  it("is null for an unknown, missing or malformed id, and never picks Default", () => {
    expect(currentModel({ ...EMPTY, model_id: "gpt-9" })).toBeNull();
    expect(currentModel({ ...EMPTY, model_id: "claude-opus-9-9" })).toBeNull();
    expect(currentModel({ ...EMPTY, model_name: "Default (recommended)" })).toBeNull();
    expect(currentModel(EMPTY)).toBeNull();
    expect(currentModel(null)).toBeNull();
    expect(currentModel({ ...EMPTY, model_id: 42 as unknown as string })).toBeNull();
  });
});

describe("modelShown", () => {
  it("uses the picker label, else the display name, else a dash", () => {
    expect(modelShown(FULL)).toBe("Opus 5.5");
    expect(modelShown({ ...EMPTY, model_id: "x-1", model_name: "Custom X" })).toBe("Custom X");
    expect(modelShown(EMPTY)).toBe("—");
    expect(modelShown(null)).toBe("—");
  });
});

describe("statsLine", () => {
  it("formats a full record", () => {
    expect(statsLine(FULL)).toBe("58.2k in · 9.4k out · context 34% · ≈3% of 5h");
  });
  it("shows dashes for missing parts and omits the 5h part when share_5h is null", () => {
    expect(statsLine(EMPTY)).toBe("— in · — out · context —");
    expect(statsLine(null)).toBe("— in · — out · context —");
    expect(statsLine({ ...FULL, share_5h: null })).toBe("58.2k in · 9.4k out · context 34%");
  });
  it("treats wrong-typed fields as missing", () => {
    const bad = { ...EMPTY, tokens_in: "5" as unknown as number, context_pct: "34" as unknown as number };
    expect(statsLine(bad)).toBe("— in · — out · context —");
  });
  it("rounds context and keeps one decimal on a small 5h share", () => {
    expect(statsLine({ ...FULL, context_pct: 33.6, share_5h: 0.4 })).toBe("58.2k in · 9.4k out · context 34% · ≈0.4% of 5h");
  });
});

describe("statsLine detail levels", () => {
  it("shortens step by step for narrow tiles", () => {
    expect(statsLine(FULL, 1)).toBe("58.2k/9.4k · ctx 34% · 5h ≈3%");
    expect(statsLine(FULL, 2)).toBe("ctx 34% · 5h ≈3%");
    expect(statsLine(FULL, 3)).toBe("ctx 34%");
  });
  it("leaves the 5h part out without data and dashes missing parts", () => {
    expect(statsLine({ ...FULL, share_5h: null }, 1)).toBe("58.2k/9.4k · ctx 34%");
    expect(statsLine({ ...FULL, share_5h: null }, 2)).toBe("ctx 34%");
    expect(statsLine(EMPTY, 1)).toBe("—/— · ctx —");
    expect(statsLine(null, 3)).toBe("ctx —");
  });
});

describe("fittingDetail", () => {
  it("picks the most detailed line that fits the room", () => {
    expect(fittingDetail([300, 200, 120, 60], 400)).toBe(0);
    expect(fittingDetail([300, 200, 120, 60], 300)).toBe(0);
    expect(fittingDetail([300, 200, 120, 60], 250)).toBe(1);
    expect(fittingDetail([300, 200, 120, 60], 100)).toBe(3);
  });
  it("falls back to the shortest line when nothing fits", () => {
    expect(fittingDetail([300, 200, 120, 60], 10)).toBe(3);
    expect(fittingDetail([300, 200, 120, 60], -5)).toBe(3);
  });
  it("steps to a shorter line as soon as the current one stops fitting", () => {
    expect(fittingDetail([300, 200, 120, 60], 299, 0)).toBe(1);
    expect(fittingDetail([300, 200, 120, 60], 119, 1)).toBe(3);
  });
  it("steps back up only once the longer line fits with slack to spare, so a line on the edge doesn't flip-flop", () => {
    expect(fittingDetail([300, 200, 120, 60], 300, 1, 8)).toBe(1); // fits exactly: stay shorter
    expect(fittingDetail([300, 200, 120, 60], 307, 1, 8)).toBe(1);
    expect(fittingDetail([300, 200, 120, 60], 308, 1, 8)).toBe(0);
    expect(fittingDetail([300, 200, 120, 60], 205, 3, 8)).toBe(2); // 1 is too tight, 2 has room
    expect(fittingDetail([300, 200, 120, 60], 300, 0, 8)).toBe(0); // the current line still fits: keep it
  });
});

describe("statsTooltip", () => {
  it("adds the model id and the API-equivalent cost", () => {
    expect(statsTooltip(FULL)).toBe("58.2k in · 9.4k out · context 34% · ≈3% of 5h\nclaude-opus-5-5 · $1.23 API-equivalent");
  });
  it("dashes a missing id or cost", () => {
    expect(statsTooltip(EMPTY)).toBe("— in · — out · context —\n— · — API-equivalent");
  });
});

describe("pendingLabel and effortLabel", () => {
  it("labels a pending model or effort", () => {
    expect(pendingLabel("model", "Fable 5.1")).toBe("→ Fable 5.1 (pending)");
    expect(pendingLabel("effort", "xhigh")).toBe("→ X-high (pending)");
  });
  it("labels effort levels, passing unknown ones through and dashing null", () => {
    expect(effortLabel("high")).toBe("High");
    expect(effortLabel("max")).toBe("Max");
    expect(effortLabel("turbo")).toBe("turbo");
    expect(effortLabel(null)).toBe("—");
  });
});

describe("sameChoice", () => {
  it("skips a choice equal to the pending value, else to the current value", () => {
    expect(sameChoice("opus", "opus", undefined)).toBe(true);
    expect(sameChoice("sonnet", "opus", undefined)).toBe(false);
    expect(sameChoice("sonnet", "opus", "sonnet")).toBe(true);
    expect(sameChoice("opus", "opus", "sonnet")).toBe(false); // undo a pending change
    expect(sameChoice("opus", null, undefined)).toBe(false);
  });
});

describe("verboseChange", () => {
  it("sends only when the chosen value differs from the tracked one", () => {
    expect(verboseChange(ctl({ verbose: false }), "on")).toBe("on");
    expect(verboseChange(ctl({ verbose: true }), "off")).toBe("off");
    expect(verboseChange(ctl({ verbose: true }), "on")).toBeNull();
    expect(verboseChange(ctl({ verbose: false }), "off")).toBeNull();
  });
  it("treats controls that have not arrived as off", () => {
    expect(verboseChange(null, "off")).toBeNull();
    expect(verboseChange(null, "on")).toBe("on");
  });
  it("compares with a pending value first (choosing it again changes nothing; going back cancels it)", () => {
    expect(verboseChange(ctl({ verbose: false, pending: { verbose: "on" } }), "on")).toBeNull();
    expect(verboseChange(ctl({ verbose: false, pending: { verbose: "on" } }), "off")).toBe("off");
  });
});

describe("verboseShown", () => {
  it("shows the state, a pending restart, or that the session is restarting", () => {
    expect(verboseShown(ctl({ verbose: true }))).toBe("On");
    expect(verboseShown(null)).toBe("Off");
    expect(verboseShown(ctl({ pending: { verbose: "on" } }))).toBe("→ On (pending)");
    expect(verboseShown(ctl({ pending: { verbose: "on" }, restarting: true }))).toBe("Restarting…");
    expect(VERBOSE_HINT).toMatch(/restarts/i);
  });
});

describe("remoteTarget", () => {
  it("flips the effective state, which a pending change overrides", () => {
    expect(remoteTarget(ctl({ remote: false }))).toBe("on");
    expect(remoteTarget(ctl({ remote: true }))).toBe("off");
    expect(remoteTarget(ctl({ remote: false, pending: { remote: "on" } }))).toBe("off");
    expect(remoteTarget(null)).toBe("on"); // not arrived yet = off
  });
});

describe("pendingWhy", () => {
  it("says what a pending change waits for", () => {
    expect(pendingWhy(ctl({ pending: { model: "Opus 5.5" }, waiting: "busy" }))).toBe("Waiting for Claude to finish");
    expect(pendingWhy(ctl({ pending: { effort: "low" }, waiting: "draft" })))
      .toBe("Waiting: the prompt box has text (Enter or Ctrl+C to clear)");
  });
  it("is empty with nothing pending, and falls back to Claude when the reason is unknown", () => {
    expect(pendingWhy(ctl())).toBe("");
    expect(pendingWhy(null)).toBe("");
    expect(pendingWhy(ctl({ pending: { model: "Opus 5.5" } }))).toBe("Waiting for Claude to finish");
  });
});

describe("satelliteLabel", () => {
  it("reports the state when nothing is queued", () => {
    expect(satelliteLabel(ctl({ remote: true }))).toBe("Remote access: on");
    expect(satelliteLabel(null)).toBe("Remote access: off");
  });
  it("says why a queued toggle is held", () => {
    expect(satelliteLabel(ctl({ pending: { remote: "on" }, waiting: "draft" })))
      .toBe("Remote access: turning on, not typed yet. Waiting: the prompt box has text (Enter or Ctrl+C to clear)");
    expect(satelliteLabel(ctl({ remote: true, pending: { remote: "off" }, waiting: "busy" })))
      .toBe("Remote access: turning off, not typed yet. Waiting for Claude to finish");
  });
});
