import { describe, expect, it, vi } from "vitest";
import { HubClient, SpawnError, type SocketLike } from "./hubClient";

class FakeSocket implements SocketLike {
  sent: string[] = [];
  readyState = 1;
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  send(data: string) { this.sent.push(data); }
  close() {}
  receive(msg: object) { this.onmessage?.({ data: JSON.stringify(msg) }); }
}

function setup() {
  const sock = new FakeSocket();
  const client = new HubClient("ws://x/?token=t", () => sock);
  sock.onopen?.();
  return { sock, client };
}

describe("HubClient", () => {
  it("spawn resolves with sid from spawned message", async () => {
    const { sock, client } = setup();
    const p = client.spawn("D:/Git/Gyrus", 120, 30);
    await Promise.resolve();
    const sent = JSON.parse(sock.sent[0]);
    expect(sent).toMatchObject({ t: "spawn", cwd: "D:/Git/Gyrus", cols: 120, rows: 30 });
    sock.receive({ t: "spawned", sid: "s1", req: sent.req });
    await expect(p).resolves.toBe("s1");
  });

  it("spawn with resume sends resume:continue, and omits it otherwise", async () => {
    const { sock, client } = setup();
    void client.spawn("D:/x", 80, 24);
    void client.spawn("D:/x", 80, 24, "continue");
    await Promise.resolve();
    expect(JSON.parse(sock.sent[0])).not.toHaveProperty("resume");
    expect(JSON.parse(sock.sent[1])).toMatchObject({ t: "spawn", resume: "continue" });
  });

  it("spawn sends autoResume false only when the switch is off (explicit, or in the resume spec)", async () => {
    const { sock, client } = setup();
    void client.spawn("D:/x", 80, 24);
    void client.spawn("D:/x", 80, 24, "continue", false);
    void client.spawn("D:/x", 80, 24, { id: "c1", autoResume: false });
    void client.spawn("D:/x", 80, 24, { id: "c1", autoResume: false }, true);
    await Promise.resolve();
    const sent = sock.sent.map((s) => JSON.parse(s));
    expect(sent[0]).not.toHaveProperty("autoResume");
    expect(sent[1]).toMatchObject({ resume: "continue", autoResume: false });
    expect(sent[2]).toMatchObject({ resume: "c1", autoResume: false });
    expect(sent[3]).not.toHaveProperty("autoResume");
  });

  it("controls carry the auto-resume switch and wait; bad values read as none", () => {
    const { sock, client } = setup();
    const got: unknown[] = [];
    client.onControls("a", (c) => got.push([c.autoResume, c.resumeAt, c.resumeBy, c.resumeNote]));
    sock.receive({ t: "controls", sid: "a", pending: {}, remote: false, verbose: false, autoResume: false, resumeAt: 1700000000, resumeBy: "gyrus", resumeNote: null });
    sock.receive({ t: "controls", sid: "a", pending: {}, remote: false, verbose: false, autoResume: true, resumeAt: "x", resumeBy: "who", resumeNote: "draft" });
    expect(got).toEqual([[false, 1700000000, "gyrus", null], [true, null, null, "draft"]]);
  });

  it("output is routed only to its sid's listener", () => {
    const { sock, client } = setup();
    const a: string[] = [];
    const b: string[] = [];
    client.onOutput("a", (d) => a.push(d));
    client.onOutput("b", (d) => b.push(d));
    sock.receive({ t: "output", sid: "a", data: "hello" });
    expect(a).toEqual(["hello"]);
    expect(b).toEqual([]);
  });

  it('resize sends {"t":"resize",...}', () => {
    const { sock, client } = setup();
    client.resize("s1", 100, 40);
    expect(JSON.parse(sock.sent.at(-1)!)).toEqual({ t: "resize", sid: "s1", cols: 100, rows: 40 });
  });

  it("spawn matches its own req when two are in flight", async () => {
    const { sock, client } = setup();
    const p1 = client.spawn("a", 80, 24);
    const p2 = client.spawn("b", 80, 24);
    const [r1, r2] = sock.sent.map((m) => JSON.parse(m).req);
    expect(r1).not.toBe(r2);
    sock.receive({ t: "spawned", sid: "s2", req: r2 });
    sock.receive({ t: "spawned", sid: "s1", req: r1 });
    await expect(p1).resolves.toBe("s1");
    await expect(p2).resolves.toBe("s2");
  });

  it("spawn_failed rejects only the matching request", async () => {
    const { sock, client } = setup();
    const p1 = client.spawn("a", 80, 24);
    const p2 = client.spawn("b", 80, 24);
    const [r1, r2] = sock.sent.map((m) => JSON.parse(m).req);
    const e1 = expect(p1).rejects.toThrow("boom");
    sock.receive({ t: "spawn_failed", req: r1, message: "boom" });
    await e1;
    sock.receive({ t: "spawned", sid: "s2", req: r2 });
    await expect(p2).resolves.toBe("s2");
  });

  it("status routed to onStatus and onAnyStatus", () => {
    const { sock, client } = setup();
    const a: unknown[] = [];
    const any: unknown[] = [];
    client.onStatus("a", (s) => a.push(s));
    client.onAnyStatus((sid, s) => any.push([sid, s.state]));
    sock.receive({ t: "status", sid: "a", state: "working", since: 1.5, message: "", ended: false });
    sock.receive({ t: "status", sid: "b", state: "idle", since: 2, message: "", ended: false });
    expect(a).toEqual([{ state: "working", since: 1.5, message: "", ended: false }]);
    expect(any).toEqual([["a", "working"], ["b", "idle"]]);
  });

  it("onDisconnect fires when socket closes", () => {
    const { sock, client } = setup();
    let n = 0;
    client.onDisconnect(() => n++);
    sock.onclose?.();
    expect(n).toBe(1);
  });

  it("focus and dismiss send commands", () => {
    const { sock, client } = setup();
    client.focus("s1");
    client.dismiss("s1");
    expect(sock.sent.map((m) => JSON.parse(m))).toEqual([{ t: "focus", sid: "s1" }, { t: "dismiss", sid: "s1" }]);
  });

  it("unmatched errors do not reject pending spawns", async () => {
    const { sock, client } = setup();
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const p = client.spawn("a", 80, 24);
    const req = JSON.parse(sock.sent[0]).req;
    sock.receive({ t: "error", sid: null, message: "bad" });
    sock.receive({ t: "status", sid: "x", state: "idle", since: 1, message: "", ended: true });
    sock.receive({ t: "error", sid: "x", message: "unknown session" });
    expect(warn).toHaveBeenCalledTimes(1);
    sock.receive({ t: "spawned", sid: "s1", req });
    await expect(p).resolves.toBe("s1");
    warn.mockRestore();
  });

  it("release sends forget to the hub and drops the sid locally", () => {
    const { sock, client } = setup();
    const status = vi.fn();
    sock.receive({ t: "status", sid: "s1", state: "working", since: 1, message: "", ended: false });
    client.onStatus("s1", status);
    client.release("s1");
    expect(JSON.parse(sock.sent.at(-1)!)).toEqual({ t: "forget", sid: "s1" });
    sock.receive({ t: "status", sid: "s1", state: "idle", since: 2, message: "", ended: false });
    expect(status).toHaveBeenCalledTimes(1);
  });

  it("forget drops a sid's listeners and cached status; kill sends kill", () => {
    const { sock, client } = setup();
    const status = vi.fn();
    const output = vi.fn();
    sock.receive({ t: "status", sid: "s1", state: "working", since: 1, message: "", ended: false });
    client.onStatus("s1", status);
    client.onOutput("s1", output);
    expect(status).toHaveBeenCalledTimes(1);
    client.forget("s1");
    sock.receive({ t: "status", sid: "s1", state: "idle", since: 2, message: "", ended: false });
    sock.receive({ t: "output", sid: "s1", data: "x" });
    expect(status).toHaveBeenCalledTimes(1);
    expect(output).not.toHaveBeenCalled();
    const late = vi.fn();
    client.onStatus("s1", late); // cache was cleared by forget, then repopulated by the later status
    expect(late).toHaveBeenCalledTimes(1);
    client.forget("s1");
    const none = vi.fn();
    client.onStatus("s1", none);
    expect(none).not.toHaveBeenCalled();
    client.kill("s1");
    expect(JSON.parse(sock.sent.at(-1)!)).toEqual({ t: "kill", sid: "s1" });
  });

  it("onDisconnect returns an unsubscribe", () => {
    const { sock, client } = setup();
    const cb = vi.fn();
    const off = client.onDisconnect(cb);
    off();
    sock.onclose?.();
    expect(cb).not.toHaveBeenCalled();
  });

  it("conversation request resolves exchanges", async () => {
    const { sock, client } = setup();
    const p = client.conversation("s1");
    expect(JSON.parse(sock.sent[0])).toEqual({ t: "conversation", sid: "s1" });
    const ex = [{ question: "q", answer: "a", tools: 2, at: 1 }];
    sock.receive({ t: "conversation", sid: "other", exchanges: [] });
    sock.receive({ t: "conversation", sid: "s1", exchanges: ex });
    await expect(p).resolves.toEqual(ex);
  });

  it("summaries request resolves the items", async () => {
    const { sock, client } = setup();
    const p = client.summaries();
    expect(JSON.parse(sock.sent[0])).toEqual({ t: "summaries" });
    const item = { sid: "s1", question: "q", answer: "a", at: 1, count: 2, activity: 5 };
    sock.receive({ t: "summaries", items: [item] });
    await expect(p).resolves.toEqual([item]);
  });

  it("history request resolves only for its sid", async () => {
    const { sock, client } = setup();
    const p = client.history("s1");
    expect(JSON.parse(sock.sent[0])).toEqual({ t: "history", sid: "s1" });
    sock.receive({ t: "history", sid: "other", exchanges: [] });
    const ex = [{ question: "q", answer: "a b", tools: 0, at: 1, last: "b" }];
    sock.receive({ t: "history", sid: "s1", exchanges: ex });
    await expect(p).resolves.toEqual(ex);
  });

  it("concurrent history calls for two sids each get their own reply", async () => {
    const { sock, client } = setup();
    const a = client.history("a");
    const b = client.history("b");
    const exb = [{ question: "qb", answer: "b", tools: 0, at: 1, last: "b" }];
    const exa = [{ question: "qa", answer: "a", tools: 0, at: 1, last: "a" }];
    sock.receive({ t: "history", sid: "b", exchanges: exb });
    sock.receive({ t: "history", sid: "a", exchanges: exa });
    await expect(a).resolves.toEqual(exa);
    await expect(b).resolves.toEqual(exb);
  });

  it("summary pushes go to subscribers until unsubscribed", () => {
    const { sock, client } = setup();
    const cb = vi.fn();
    const off = client.onSummary(cb);
    const sum = { sid: "s1", question: null, answer: null, at: null, count: 0, activity: 3 };
    sock.receive({ t: "summary", ...sum });
    expect(cb).toHaveBeenCalledWith(sum);
    off();
    sock.receive({ t: "summary", ...sum });
    expect(cb).toHaveBeenCalledTimes(1);
  });

  it("conversation_changed routed to subscriber", () => {
    const { sock, client } = setup();
    const a = vi.fn();
    const b = vi.fn();
    const offA = client.onConversationChanged("a", a);
    client.onConversationChanged("b", b);
    sock.receive({ t: "conversation_changed", sid: "a" });
    expect(a).toHaveBeenCalledTimes(1);
    expect(b).not.toHaveBeenCalled();
    offA();
    sock.receive({ t: "conversation_changed", sid: "a" });
    expect(a).toHaveBeenCalledTimes(1);
  });
});

describe("HubClient limits, stats, controls", () => {
  const lim = { t: "limits", five_hour: { pct: 62, resets_at: 2000 }, seven_day: null, at: 1000 };

  it("replays the last limits to a late subscriber", () => {
    const { sock, client } = setup();
    sock.receive(lim);
    const got: unknown[] = [];
    client.onLimits((l) => got.push(l));
    expect(got).toEqual([{ five_hour: { pct: 62, resets_at: 2000 }, seven_day: null, at: 1000 }]);
    sock.receive({ ...lim, at: 1100 });
    expect(got).toHaveLength(2);
  });

  it("onLimits unsubscribes", () => {
    const { sock, client } = setup();
    const got: unknown[] = [];
    const off = client.onLimits((l) => got.push(l));
    off();
    sock.receive(lim);
    expect(got).toEqual([]);
  });

  it("replays stats and controls per sid", () => {
    const { sock, client } = setup();
    sock.receive({ t: "stats", sid: "a", model_id: "m", model_name: "Opus", effort: "high", tokens_in: 1, tokens_out: 2, context_pct: 3, cost_usd: 0.5, share_5h: null });
    sock.receive({ t: "controls", sid: "a", pending: { model: "sonnet" }, remote: true, verbose: false });
    const stats: unknown[] = [];
    const ctl: unknown[] = [];
    client.onStats("a", (s) => stats.push(s));
    client.onControls("a", (c) => ctl.push(c));
    client.onStats("b", (s) => stats.push(s));
    expect(stats).toEqual([{ model_id: "m", model_name: "Opus", effort: "high", tokens_in: 1, tokens_out: 2, context_pct: 3, cost_usd: 0.5, share_5h: null }]);
    expect(ctl).toEqual([{ pending: { model: "sonnet" }, waiting: null, restarting: false, remote: true, verbose: false,
      autoResume: true, resumeAt: null, resumeBy: null, resumeNote: null }]);
  });

  it("reports a session restart (verbose) to onRestarted, and the restarting flag in controls", () => {
    const { sock, client } = setup();
    let restarts = 0;
    const flags: boolean[] = [];
    client.onRestarted("a", () => { restarts += 1; });
    client.onControls("a", (c) => flags.push(c.restarting));
    sock.receive({ t: "controls", sid: "a", pending: { verbose: "on" }, restarting: true, remote: false, verbose: false });
    sock.receive({ t: "restarted", sid: "a" });
    sock.receive({ t: "restarted", sid: "b" });
    expect(restarts).toBe(1);
    expect(flags).toEqual([true]);
    client.forget("a");
    sock.receive({ t: "restarted", sid: "a" });
    expect(restarts).toBe(1);
  });

  it("controls carry why a change is pending; anything else is null", () => {
    const { sock, client } = setup();
    const got: unknown[] = [];
    client.onControls("a", (c) => got.push(c.waiting));
    sock.receive({ t: "controls", sid: "a", pending: { effort: "low" }, waiting: "draft", remote: false, verbose: false });
    sock.receive({ t: "controls", sid: "a", pending: { effort: "low" }, waiting: "busy", remote: false, verbose: false });
    sock.receive({ t: "controls", sid: "a", pending: {}, waiting: "bogus", remote: false, verbose: false });
    expect(got).toEqual(["draft", "busy", null]);
  });

  it("onAnyControls reports every session and replays; forget drops it", () => {
    const { sock, client } = setup();
    sock.receive({ t: "controls", sid: "a", pending: {}, remote: true, verbose: false });
    const seen: string[] = [];
    client.onAnyControls((sid, c) => seen.push(`${sid}:${c.remote}`));
    sock.receive({ t: "controls", sid: "b", pending: {}, remote: false, verbose: false });
    expect(seen).toEqual(["a:true", "b:false"]);
    client.forget("a");
    const again: string[] = [];
    client.onAnyControls((sid) => again.push(sid));
    expect(again).toEqual(["b"]);
  });

  it("control sends the message shape", () => {
    const { sock, client } = setup();
    client.control("s1", "model", "opus");
    client.control("s1", "cancel", null);
    expect(JSON.parse(sock.sent[0])).toEqual({ t: "control", sid: "s1", kind: "model", value: "opus" });
    expect(JSON.parse(sock.sent[1])).toEqual({ t: "control", sid: "s1", kind: "cancel", value: null });
  });

  it("routes a session's control errors and attention to onNotice; other errors stay in the console", () => {
    const { sock, client } = setup();
    const got: unknown[] = [];
    client.onNotice("a", (n) => got.push(n));
    sock.receive({ t: "error", sid: "a", kind: "model", message: "picker didn't open" });
    sock.receive({ t: "attention", sid: "a", message: "answer it in the terminal" });
    sock.receive({ t: "error", sid: "b", kind: "remote", message: "other tile" });
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    sock.receive({ t: "error", sid: "a", message: "unknown session" });
    warn.mockRestore();
    expect(got).toEqual([
      { kind: "error", message: "picker didn't open" },
      { kind: "attention", message: "answer it in the terminal" },
    ]);
    client.forget("a");
    sock.receive({ t: "attention", sid: "a", message: "gone" });
    expect(got).toHaveLength(2);
  });

  // ---- Plan 7: resume, restore file, conversation queries ----

  it("spawn with a resume object sends the id and the saved settings", async () => {
    const { sock, client } = setup();
    void client.spawn("D:/x", 80, 24, { id: "c1", model: "claude-haiku-5-5", effort: "high", verbose: true });
    void client.spawn("D:/x", 80, 24, { id: "c2" });
    const [a, b] = sock.sent.map((m) => JSON.parse(m));
    expect(a).toMatchObject({ t: "spawn", cwd: "D:/x", resume: "c1", model: "claude-haiku-5-5", effort: "high", verbose: true });
    expect(b).toMatchObject({ t: "spawn", resume: "c2" });
    expect(b).not.toHaveProperty("model");
    expect(b).not.toHaveProperty("effort");
    expect(b).not.toHaveProperty("verbose");
  });

  it("spawn_failed rejects with its reason and message", async () => {
    const { sock, client } = setup();
    const p = client.spawn("D:/gone", 80, 24, { id: "c1" });
    const req = JSON.parse(sock.sent[0]).req;
    sock.receive({ t: "spawn_failed", req, reason: "folder", message: "The folder is gone." });
    await expect(p).rejects.toMatchObject({ reason: "folder", message: "The folder is gone." });
  });

  it("snapshot sends enabled and the sessions", () => {
    const { sock, client } = setup();
    client.snapshot(true, [{ sid: "s1", name: "A", slot: 0, minimized: false, pinned: true }]);
    expect(JSON.parse(sock.sent.at(-1)!)).toEqual({
      t: "snapshot", enabled: true, sessions: [{ sid: "s1", name: "A", slot: 0, minimized: false, pinned: true }],
    });
  });

  it("snapshot without flush resolves at once and sends no req", async () => {
    const { sock, client } = setup();
    await expect(client.snapshot(true, [])).resolves.toBe(true);
    expect(JSON.parse(sock.sent.at(-1)!)).toEqual({ t: "snapshot", enabled: true, sessions: [] });
  });

  it("a flushed snapshot resolves when the hub answers saved for its req", async () => {
    const { sock, client } = setup();
    let done: boolean | null = null;
    const p = client.snapshot(true, [], { flush: true }).then((ok) => (done = ok));
    const sent = JSON.parse(sock.sent.at(-1)!);
    expect(sent).toMatchObject({ t: "snapshot", enabled: true, sessions: [], flush: true });
    expect(typeof sent.req).toBe("string");
    sock.receive({ t: "saved", req: "other", ok: true });
    await Promise.resolve();
    expect(done).toBeNull();
    sock.receive({ t: "saved", req: sent.req, ok: true });
    await expect(p).resolves.toBe(true);
  });

  it("a flushed snapshot resolves false when the hub couldn't save it", async () => {
    const { sock, client } = setup();
    const p = client.snapshot(true, [], { flush: true });
    sock.receive({ t: "saved", req: JSON.parse(sock.sent.at(-1)!).req, ok: false });
    await expect(p).resolves.toBe(false);
  });

  it("a flushed snapshot resolves false when the socket closes, and at once after", async () => {
    const { sock, client } = setup();
    const p = client.snapshot(true, [], { flush: true });
    sock.onclose?.();
    await expect(p).resolves.toBe(false);
    await expect(client.snapshot(true, [], { flush: true })).resolves.toBe(false);
  });

  it("conversations and outside resolve by req", async () => {
    const { sock, client } = setup();
    const c1 = client.conversations("D:/a");
    const c2 = client.conversations("D:/b");
    const o = client.outside();
    const [r1, r2, r3] = sock.sent.map((m) => JSON.parse(m));
    expect(r1).toMatchObject({ t: "conversations", cwd: "D:/a" });
    expect(r3).toMatchObject({ t: "outside" });
    const row = { id: "x", first: "q", last: "q", at: 1, count: 1, questions: ["q"], tag: "open", sid: "s1" };
    sock.receive({ t: "conversations", req: r2.req, items: [] });
    sock.receive({ t: "conversations", req: r1.req, items: [row] });
    sock.receive({ t: "outside", req: r3.req, items: [{ id: "y", cwd: "D:/c", at: 2, question: "q", answer: "a" }] });
    await expect(c1).resolves.toEqual([row]);
    await expect(c2).resolves.toEqual([]);
    await expect(o).resolves.toEqual([{ id: "y", cwd: "D:/c", at: 2, question: "q", answer: "a" }]);
  });

  it("outside gives up after 10 s when the hub never answers, and a late reply is ignored", async () => {
    vi.useFakeTimers();
    try {
      const { sock, client } = setup();
      const o = client.outside().catch((e: Error) => e);
      const r = JSON.parse(sock.sent[0]);
      await vi.advanceTimersByTimeAsync(9_999);
      sock.receive({ t: "outside", req: "other", items: [] });
      await vi.advanceTimersByTimeAsync(2);
      expect(await o).toBeInstanceOf(Error);
      expect(() => sock.receive({ t: "outside", req: r.req, items: [] })).not.toThrow();
    } finally {
      vi.useRealTimers();
    }
  });

  it("onAgents reports each sid's rows until unsubscribed", () => {
    const { sock, client } = setup();
    const got: Array<[string, unknown[]]> = [];
    const off = client.onAgents((sid, rows) => got.push([sid, rows]));
    const row = { id: "a1", kind: "agent", task: "Explore the repo", type: "Explore", started: 10, now: "Reading x.py" };
    sock.receive({ t: "agents", sid: "s1", rows: [row] });
    sock.receive({ t: "agents", sid: "s2", rows: [] });
    off();
    sock.receive({ t: "agents", sid: "s1", rows: [] });
    expect(got).toEqual([["s1", [row]], ["s2", []]]);
  });

  it("onAgents treats missing rows as none", () => {
    const { sock, client } = setup();
    const cb = vi.fn();
    client.onAgents(cb);
    sock.receive({ t: "agents", sid: "s1" });
    expect(cb).toHaveBeenCalledWith("s1", []);
  });

  it("onIds reports each sid's Claude id until unsubscribed", () => {
    const { sock, client } = setup();
    const got: Array<[string, string]> = [];
    const off = client.onIds((sid, id) => got.push([sid, id]));
    sock.receive({ t: "ids", sid: "s1", claudeId: "c1" });
    sock.receive({ t: "ids", sid: "s2", claudeId: "c2" });
    off();
    sock.receive({ t: "ids", sid: "s1", claudeId: "c3" });
    expect(got).toEqual([["s1", "c1"], ["s2", "c2"]]);
  });

  it("a closed socket fails pending spawns (reason start) and rejects pending queries; later ones fail at once", async () => {
    const { sock, client } = setup();
    const spawn = client.spawn("D:/x", 80, 24).catch((e: SpawnError) => e);
    const convs = client.conversations("D:/x").catch((e: Error) => e);
    const out = client.outside().catch((e: Error) => e);
    const hist = client.history("s1").catch((e: Error) => e);
    sock.onclose?.();
    const err = await spawn;
    expect(err).toBeInstanceOf(SpawnError);
    expect((err as SpawnError).reason).toBe("start");
    for (const p of [convs, out, hist]) expect(await p).toBeInstanceOf(Error);
    await expect(client.spawn("D:/x", 80, 24)).rejects.toMatchObject({ reason: "start" });
    await expect(client.outside()).rejects.toBeInstanceOf(Error);
  });

  it("conversation() rejects when the hub answers with an error for that session, and when the socket closes; later calls fail at once", async () => {
    const { sock, client } = setup();
    const a = client.conversation("s1").catch((e: Error) => e);
    const b = client.conversation("s2").catch((e: Error) => e);
    sock.receive({ t: "error", sid: "s1", message: "unknown session" });
    expect(await a).toMatchObject({ message: "unknown session" });
    sock.receive({ t: "conversation", sid: "s2", exchanges: [] }); // another session's wait is untouched
    expect(await b).toEqual([]);
    const c = client.conversation("s3").catch((e: Error) => e);
    sock.onclose?.();
    expect(await c).toBeInstanceOf(Error);
    await expect(client.conversation("s4")).rejects.toBeInstanceOf(Error);
  });

  it("conversation() rejects when the session is forgotten while it waits", async () => {
    const { client } = setup();
    const p = client.conversation("s1").catch((e: Error) => e);
    client.forget("s1");
    expect(await p).toBeInstanceOf(Error);
  });

  it("summaries() rejects when the socket closes, and at once on a closed socket", async () => {
    const { sock, client } = setup();
    const p = client.summaries().catch((e: Error) => e);
    sock.receive({ t: "summaries", items: [] });
    expect(await p).toEqual([]);
    const q = client.summaries().catch((e: Error) => e);
    sock.onclose?.();
    expect(await q).toBeInstanceOf(Error);
    await expect(client.summaries()).rejects.toBeInstanceOf(Error);
  });

  it("claudeId keeps each sid's latest Claude id until the sid is forgotten", () => {
    const { sock, client } = setup();
    sock.receive({ t: "ids", sid: "s1", claudeId: "c1" });
    sock.receive({ t: "ids", sid: "s1", claudeId: "c2" });
    expect(client.claudeId("s1")).toBe("c2");
    expect(client.claudeId("s2")).toBeUndefined();
    client.forget("s1");
    expect(client.claudeId("s1")).toBeUndefined();
  });

  it("onOpenFolder reports a handed-off folder (null: just come to the front) until unsubscribed", () => {
    const { sock, client } = setup();
    const got: Array<string | null> = [];
    const off = client.onOpenFolder((cwd) => got.push(cwd));
    sock.receive({ t: "open_folder", cwd: "D:\\a" });
    sock.receive({ t: "open_folder", cwd: null });
    sock.receive({ t: "open_folder" });
    off();
    sock.receive({ t: "open_folder", cwd: "D:\\b" });
    expect(got).toEqual(["D:\\a", null, null]);
  });

  it("a dropped socket with live sessions reconnects and reclaims them; lost ones report exit", async () => {
    vi.useFakeTimers();
    const socks: FakeSocket[] = [];
    const client = new HubClient("ws://x/?token=t", () => { const k = new FakeSocket(); socks.push(k); return k; });
    socks[0].onopen?.();
    const p1 = client.spawn("D:/x", 80, 24);
    const p2 = client.spawn("D:/x", 80, 24);
    socks[0].receive({ t: "spawned", sid: "a", req: JSON.parse(socks[0].sent[0]).req });
    socks[0].receive({ t: "spawned", sid: "b", req: JSON.parse(socks[0].sent[1]).req });
    await Promise.all([p1, p2]);
    const exited = vi.fn();
    client.onExit("b", exited);
    const gone = vi.fn();
    client.onDisconnect(gone);
    socks[0].onclose?.();
    expect(gone).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1500);
    expect(socks).toHaveLength(2);
    socks[1].onopen?.();
    expect(JSON.parse(socks[1].sent[0])).toEqual({ t: "reclaim", sids: ["a", "b"] });
    socks[1].receive({ t: "reclaimed", sids: ["a"] });
    expect(exited).toHaveBeenCalledWith(null);
    expect(gone).not.toHaveBeenCalled();
    vi.useRealTimers();
  });

  it("a drop at PC sleep still reconnects on wake: hours asleep don't use up the retries", () => {
    vi.useFakeTimers();
    const socks: FakeSocket[] = [];
    const client = new HubClient("ws://x/?token=t", () => { const k = new FakeSocket(); socks.push(k); return k; });
    socks[0].onopen?.();
    void client.spawn("D:/x", 80, 24);
    socks[0].receive({ t: "spawned", sid: "a", req: JSON.parse(socks[0].sent[0]).req });
    const gone = vi.fn();
    client.onDisconnect(gone);
    socks[0].onclose?.(); // the PC goes to sleep
    vi.setSystemTime(Date.now() + 8 * 3600_000); // wakes hours later (timers were frozen meanwhile)
    vi.advanceTimersByTime(1500);
    expect(socks).toHaveLength(2);
    socks[1].onclose?.(); // the first try right after wake fails
    expect(gone).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1500);
    expect(socks).toHaveLength(3);
    socks[2].onopen?.();
    expect(JSON.parse(socks[2].sent[0])).toEqual({ t: "reclaim", sids: ["a"] });
    vi.useRealTimers();
  });

  it("gives up reconnecting after about a minute of failed tries", () => {
    vi.useFakeTimers();
    const socks: FakeSocket[] = [];
    const client = new HubClient("ws://x/?token=t", () => { const k = new FakeSocket(); socks.push(k); return k; });
    socks[0].onopen?.();
    void client.spawn("D:/x", 80, 24);
    socks[0].receive({ t: "spawned", sid: "a", req: JSON.parse(socks[0].sent[0]).req });
    const gone = vi.fn();
    client.onDisconnect(gone);
    socks[0].onclose?.();
    for (let i = 0; i < 100 && !gone.mock.calls.length; i++) {
      vi.advanceTimersByTime(1500);
      socks[socks.length - 1].onclose?.();
    }
    expect(gone).toHaveBeenCalledTimes(1);
    expect(socks.length).toBeGreaterThan(40);
    expect(socks.length).toBeLessThan(70);
    vi.useRealTimers();
  });
});

describe("HubClient.sleep (v1.0.37)", () => {
  it("sends sleep and resolves with the record, then forgets the sid", async () => {
    const { sock, client } = setup();
    sock.receive({ t: "ids", sid: "s1", claudeId: "c1" });
    const p = client.sleep("s1");
    const sent = JSON.parse(sock.sent.at(-1)!);
    expect(sent).toMatchObject({ t: "sleep", sid: "s1" });
    sock.receive({ t: "slept", req: sent.req, record: { cwd: "D:/a", claudeId: "c1", model: "opus", effort: null, verbose: false } });
    await expect(p).resolves.toEqual({ cwd: "D:/a", claudeId: "c1", model: "opus", effort: null, verbose: false });
    expect(client.claudeId("s1")).toBeUndefined();
  });
  it("resolves null for no record, and when the socket closes", async () => {
    const { sock, client } = setup();
    const p = client.sleep("s1");
    sock.receive({ t: "slept", req: JSON.parse(sock.sent.at(-1)!).req, record: null });
    await expect(p).resolves.toBeNull();
    const q = client.sleep("s2");
    sock.onclose?.();
    await expect(q).resolves.toBeNull();
    await expect(client.sleep("s3")).resolves.toBeNull();
  });
});
