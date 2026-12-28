import { useEffect, useState } from "react";
import { subscribeToast, type ToastState } from "./toastStore";
import "./Toast.css";

export function Toast() {
  const [toast, setToast] = useState<ToastState | null>(null);
  useEffect(() => subscribeToast(setToast), []);
  if (!toast) return null;
  return <div key={toast.id} className="toast" role="status" aria-live="polite">{toast.text}</div>;
}
