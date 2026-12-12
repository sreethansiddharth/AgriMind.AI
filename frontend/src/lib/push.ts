// Web Push helpers: service worker registration, subscribing this device, and clean-up at sign-out.
// Never log or show the push endpoint or keys.

import { api, ApiError } from "./api";

export type PushPermission = "unsupported" | "default" | "granted" | "denied";

const idKey = (userId: string) => `am_push_id_${userId}`;

const SETUP_FAILED = "This device could not be set up for notifications. Please try again.";
const READY_TIMEOUT_MS = 10_000;

// Replaces technical browser errors (DOMException and the like) with one plain message.
async function plain<T>(work: () => T | Promise<T>): Promise<T> {
  try {
    return await work();
  } catch {
    throw new Error(SETUP_FAILED);
  }
}

export function pushSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    window.isSecureContext &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  );
}

export function pushPermission(): PushPermission {
  if (typeof window === "undefined" || !("Notification" in window)) return "unsupported";
  const p = Notification.permission;
  return p === "granted" || p === "denied" || p === "default" ? p : "unsupported";
}

export function needsHomeScreen(): boolean {
  if (typeof navigator === "undefined") return false;
  const ua = navigator.userAgent || "";
  const iosDevice = /iPhone|iPad/.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  if (!iosDevice) return false;
  const standalone = !!(navigator as any).standalone || window.matchMedia("(display-mode: standalone)").matches;
  return !standalone;
}

export async function registerServiceWorker(): Promise<void> {
  try {
    if (!pushSupported()) return;
    await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  } catch {
    // never block the app
  }
}

// The app-shell worker is the same file; it is registered whether or not push works on this device.
export async function registerAppWorker(): Promise<void> {
  try {
    if (typeof window === "undefined" || !window.isSecureContext || !("serviceWorker" in navigator)) return;
    await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  } catch {
    // never block the app
  }
}

function base64UrlToBytes(value: string): Uint8Array {
  const padded = value.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(value.length / 4) * 4, "=");
  const raw = atob(padded);
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

// navigator.serviceWorker.ready never settles without a worker, so check for a registration first.
async function readyRegistration(): Promise<ServiceWorkerRegistration> {
  const find = () => plain(() => navigator.serviceWorker.getRegistration("/"));
  if (!(await find())) {
    await registerServiceWorker(); // the attempt at page load may have failed
    if (!(await find())) throw new Error(SETUP_FAILED);
  }
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Error(SETUP_FAILED)), READY_TIMEOUT_MS);
  });
  try {
    return await Promise.race([navigator.serviceWorker.ready, timeout]);
  } finally {
    clearTimeout(timer);
  }
}

export async function enablePush(userId: string): Promise<{ id: string }> {
  if (!pushSupported()) throw new Error("This browser cannot receive phone notifications.");
  let permission = Notification.permission;
  if (permission === "default") permission = await Notification.requestPermission();
  if (permission === "default") throw new Error("Notifications were not allowed. Tap the button again and choose Allow.");
  if (permission !== "granted") {
    throw new Error("Notifications are blocked in this browser. Allow them in the browser settings and try again.");
  }

  const config = await api<{ enabled: boolean; public_key: string | null }>("/notifications/push/config");
  if (!config.enabled || !config.public_key) {
    throw new Error("Phone notifications are not switched on for this server yet.");
  }
  const publicKey = config.public_key;
  const key = await plain(() => base64UrlToBytes(publicKey));

  const reg = await readyRegistration();
  // Never reuse a subscription: the push service may have dropped it, and the server would get the dead address again.
  const old = await plain(() => reg.pushManager.getSubscription());
  if (old) await plain(() => old.unsubscribe());
  const sub = await plain(() => reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }));
  const json = await plain(() => sub.toJSON());
  if (!json.endpoint || !json.keys?.p256dh || !json.keys?.auth) {
    throw new Error(SETUP_FAILED);
  }
  const saved = await api<{ id: string | number }>("/notifications/push/subscribe", {
    method: "POST",
    body: { endpoint: json.endpoint, keys: { p256dh: json.keys.p256dh, auth: json.keys.auth } },
  });
  const id = String(saved.id);
  try {
    localStorage.setItem(idKey(userId), id);
  } catch {
    // storage may be unavailable
  }
  return { id };
}

export async function disablePush(userId: string): Promise<void> {
  if (pushSupported()) {
    try {
      // getRegistration, not .ready: .ready never settles when no worker could be registered.
      const reg = await navigator.serviceWorker.getRegistration("/");
      const sub = await reg?.pushManager.getSubscription();
      if (sub) await sub.unsubscribe();
    } catch {
      // the server record is removed below either way
    }
  }
  let id: string | null = null;
  try {
    id = localStorage.getItem(idKey(userId));
  } catch {
    id = null;
  }
  if (id) {
    try {
      // toast: false so that an already-removed device (404) does not show an error.
      await api(`/notifications/push/subscriptions/${encodeURIComponent(id)}`, { method: "DELETE", toast: false });
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 404)) throw e;
    }
  }
  try {
    localStorage.removeItem(idKey(userId));
  } catch {
    // ignore
  }
}

async function removeNow(): Promise<void> {
  if (!pushSupported()) return;
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = await reg?.pushManager.getSubscription();
  if (!sub) return;
  const endpoint = sub.endpoint;
  // Run together: a hanging server request must not stop the browser-side unsubscribe.
  await Promise.allSettled([
    sub.unsubscribe(),
    api("/notifications/push/unsubscribe", { method: "POST", body: { endpoint }, toast: false }),
  ]);
}

/** Used at sign-out. Never throws and never waits more than about 3 seconds. */
export async function removeThisDevice(): Promise<void> {
  try {
    await Promise.race([removeNow().catch(() => undefined), new Promise<void>((r) => setTimeout(r, 3000))]);
  } catch {
    // ignore
  }
}
