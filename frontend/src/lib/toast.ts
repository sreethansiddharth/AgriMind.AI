// A tiny toast store so any code (React or not, e.g. the api() helper) can show a toast.
// <ToastProvider> (components/Toast.tsx) subscribes to it and renders the stacked cards.
import type { ReactNode } from "react";

export type ToastTone = "success" | "info" | "warning" | "error" | "welcome";

export type ToastInput = {
  title: ReactNode;
  description?: ReactNode;
  tone?: ToastTone;
  /** Optional call to action shown as a link under the text. */
  action?: { label: string; to: string };
  /** Milliseconds before it closes by itself; 0 keeps it until closed. */
  duration?: number;
  /** Toasts with the same key replace each other instead of stacking (e.g. "offline"). */
  key?: string;
  /** Confirm / prompt toasts: buttons (and a text box for prompts) that resolve `onResolve`. */
  kind?: "message" | "confirm" | "prompt";
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  defaultValue?: string;
  placeholder?: string;
  onResolve?: (value: boolean | string | null) => void;
};

type Listener = (t: ToastInput) => void;
const listeners = new Set<Listener>();

export function subscribeToasts(fn: Listener): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** Show a toast from anywhere. */
export function notify(t: ToastInput): void {
  listeners.forEach((fn) => fn(t));
}

export const toastSuccess = (title: ReactNode, description?: ReactNode) => notify({ tone: "success", title, description });
export const toastError = (title: ReactNode, description?: ReactNode) => notify({ tone: "error", title, description, duration: 8000 });
export const toastInfo = (title: ReactNode, description?: ReactNode) => notify({ tone: "info", title, description });

/** In-app replacement for window.confirm(): resolves true when the user confirms. */
export function confirmToast(opts: { title: ReactNode; description?: ReactNode; confirmLabel?: string; cancelLabel?: string; danger?: boolean }): Promise<boolean> {
  if (listeners.size === 0) return Promise.resolve(window.confirm(String(opts.title)));
  return new Promise((resolve) => notify({
    tone: opts.danger ? "error" : "warning", duration: 0, kind: "confirm", key: "confirm", ...opts,
    onResolve: (v) => resolve(v === true),
  }));
}

/** In-app replacement for window.prompt(): resolves the typed text, or null when cancelled. */
export function promptToast(opts: { title: ReactNode; description?: ReactNode; defaultValue?: string; placeholder?: string; confirmLabel?: string }): Promise<string | null> {
  if (listeners.size === 0) return Promise.resolve(window.prompt(String(opts.title), opts.defaultValue));
  return new Promise((resolve) => notify({
    tone: "info", duration: 0, kind: "prompt", key: "prompt", ...opts,
    onResolve: (v) => resolve(typeof v === "string" ? v : null),
  }));
}
