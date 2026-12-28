// Tiny toast store: one toast at a time, a newer one replaces the current one.
export interface ToastState { id: number; text: string; }
export const TOAST_MS = 1500;

type Listener = (t: ToastState | null) => void;
let listeners: Listener[] = [];
let current: ToastState | null = null;
let nextId = 1;
let timer: ReturnType<typeof setTimeout> | null = null;

function emit(): void {
  for (const l of listeners) l(current);
}

export function showToast(text: string, ms: number = TOAST_MS): void {
  if (timer !== null) clearTimeout(timer);
  current = { id: nextId++, text };
  emit();
  timer = setTimeout(() => {
    timer = null;
    current = null;
    emit();
  }, ms);
}

export function subscribeToast(l: Listener): () => void {
  listeners.push(l);
  l(current);
  return () => {
    listeners = listeners.filter((x) => x !== l);
  };
}
