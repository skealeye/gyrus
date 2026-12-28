// Run fn once calls have stopped for quietMs (trailing debounce).
export function settle(fn: () => void, quietMs: number): (() => void) & { cancel: () => void } {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const run = () => {
    clearTimeout(timer);
    timer = setTimeout(fn, quietMs);
  };
  return Object.assign(run, { cancel: () => clearTimeout(timer) });
}
