import { useSyncExternalStore } from "react";

/**
 * One shared one-second clock for everything that shows a running time (status pills, alerts, usage meters, ...).
 * It ticks only while something listens, and a component subscribes with a selector, so it re-renders only when what it
 * shows changes (a pill's text, an alert level) rather than the whole app re-rendering every second.
 */
const listeners = new Set<() => void>();
let timer: ReturnType<typeof setInterval> | null = null;
let current = Date.now() / 1000;
let readAt = Date.now();

const refresh = () => {
  readAt = Date.now();
  current = readAt / 1000;
};

export function subscribeClock(fn: () => void): () => void {
  listeners.add(fn);
  if (!timer) {
    refresh();
    timer = setInterval(() => {
      refresh();
      for (const l of [...listeners]) l();
    }, 1000);
  }
  return () => {
    listeners.delete(fn);
    if (listeners.size === 0 && timer) {
      clearInterval(timer);
      timer = null;
    }
  };
}

/** Epoch seconds as of the last tick. With nobody listening there is no tick, so it is re-read when stale; repeated reads in one render agree. */
export function readClock(): number {
  if (!timer && Date.now() - readAt > 250) refresh();
  return current;
}

/**
 * `select(now)` re-evaluated each second; the component re-renders only when the result changes. The result must be a
 * primitive (compared with Object.is), e.g. a label string or a level name.
 */
export function useClock<T extends string | number | boolean | null | undefined>(select: (now: number) => T): T {
  return useSyncExternalStore(subscribeClock, () => select(readClock()));
}

/** Epoch seconds, re-rendering every second. For small components only: prefer useClock with a selector. */
export const useNow = (): number => useClock((n) => n);
