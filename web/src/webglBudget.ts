/**
 * Which terminals may hold a WebGL context. Chromium keeps ~16 live contexts per page and drops the oldest past that;
 * a dropped tile falls back to the DOM renderer, and re-creating it just drops another. So at most `max` tiles hold one
 * (the rest use the DOM renderer), a tile asking while the budget is full is refused, and only the focused tile may
 * take one from the least recently used holder. A tile whose context was lost stays off WebGL for a cooldown.
 */
export const MAX_WEBGL_TILES = 12;
export const LOSS_COOLDOWN_MS = 15_000;

export class WebglBudget {
  private holders = new Map<string, () => void>(); // id -> drop(); insertion order is least recently used first
  private blockedUntil = new Map<string, number>();
  private focused: string | null = null;

  private readonly max: number;
  private readonly now: () => number;

  constructor(max = MAX_WEBGL_TILES, now: () => number = Date.now) {
    this.max = max;
    this.now = now;
  }

  get size(): number {
    return this.holders.size;
  }

  holds(id: string): boolean {
    return this.holders.has(id);
  }

  /** The tile with keyboard focus: it is never the one evicted, and it may evict. */
  focus(id: string): void {
    this.focused = id;
    this.touch(id);
  }

  touch(id: string): void {
    const drop = this.holders.get(id);
    if (drop) {
      this.holders.delete(id);
      this.holders.set(id, drop);
    }
  }

  /** True when `id` may create (or already has) a context. `drop` is called if the tile is later evicted. */
  acquire(id: string, drop: () => void): boolean {
    if (this.holders.has(id)) {
      this.holders.set(id, drop);
      return true;
    }
    if ((this.blockedUntil.get(id) ?? 0) > this.now()) return false;
    if (this.holders.size >= this.max) {
      if (id !== this.focused) return false;
      const victim = [...this.holders.keys()].find((k) => k !== this.focused);
      if (victim === undefined) return false;
      const evict = this.holders.get(victim)!;
      this.holders.delete(victim);
      try {
        evict();
      } catch {
        // the victim is already torn down
      }
    }
    this.holders.set(id, drop);
    return true;
  }

  release(id: string): void {
    this.holders.delete(id);
  }

  /** The context was lost (dropped by the browser): no new one for this tile until the cooldown is over. */
  markLost(id: string): void {
    this.holders.delete(id);
    this.blockedUntil.set(id, this.now() + LOSS_COOLDOWN_MS);
  }

  /** The tile is gone for good. */
  forget(id: string): void {
    this.holders.delete(id);
    this.blockedUntil.delete(id);
    if (this.focused === id) this.focused = null;
  }
}

export const webglBudget = new WebglBudget();
