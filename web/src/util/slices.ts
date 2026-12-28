/**
 * Runs queued jobs in short slices: jobs run back to back until `budgetMs` has passed, then the queue yields to the
 * event loop (so input and paint can happen) and carries on. Lower `priority` runs first; equal priorities keep their
 * order. Used to spread the heavy per-tile work (terminal creation, glyph-atlas rebuilds) over many tasks.
 */
export interface SliceJob { cancel(): void }
export interface SliceQueue {
  add(fn: () => void, priority?: number): SliceJob;
  /** Jobs still waiting. */
  readonly size: number;
}

interface Opts { budgetMs?: number; now?: () => number; yieldFn?: (resume: () => void) => void }

/** Yields with a message event: unlike setTimeout it has no 4 ms clamp, and unlike requestAnimationFrame it runs in a hidden window. */
function defaultYield(resume: () => void): void {
  if (typeof MessageChannel === "function") {
    const ch = new MessageChannel();
    ch.port1.onmessage = () => { ch.port1.close(); resume(); };
    ch.port2.postMessage(0);
  } else {
    setTimeout(resume, 0);
  }
}

export function createSliceQueue({ budgetMs = 12, now = () => performance.now(), yieldFn = defaultYield }: Opts = {}): SliceQueue {
  interface Item { fn: () => void; priority: number; seq: number; live: boolean }
  const items: Item[] = [];
  let seq = 0;
  let scheduled = false;

  const take = (): Item | undefined => {
    let best = -1;
    for (let i = 0; i < items.length; i++) {
      const it = items[i];
      if (best < 0 || it.priority < items[best].priority || (it.priority === items[best].priority && it.seq < items[best].seq)) best = i;
    }
    return best < 0 ? undefined : items.splice(best, 1)[0];
  };
  const pump = () => {
    scheduled = false;
    const start = now();
    for (let it = take(); it; it = take()) {
      if (it.live) {
        try {
          it.fn();
        } catch (e) {
          console.error(e); // report it, but keep the queue going
        }
      }
      if (items.length && now() - start >= budgetMs) break;
    }
    if (items.length) schedule();
  };
  const schedule = () => {
    if (scheduled) return;
    scheduled = true;
    yieldFn(pump);
  };

  return {
    add(fn, priority = 1) {
      const item: Item = { fn, priority, seq: seq++, live: true };
      items.push(item);
      schedule();
      return { cancel() { item.live = false; const i = items.indexOf(item); if (i >= 0) items.splice(i, 1); } };
    },
    get size() { return items.length; },
  };
}

/** The one queue the app shares, so that every tile's work is spread together. */
export const sliceQueue: SliceQueue = createSliceQueue();
