// Web Push helpers: service worker registration, subscribing this device, and clean-up at sign-out.
// Never log or show the push endpoint or keys.

import { api, ApiError } from "./api";

export type PushPermission = "unsupported" | "default" | "granted" | "denied";

const idKey = (userId: string) => `am_push_id_${userId}`;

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

function base64UrlToBytes(value: string): Uint8Array {
  const padded = value.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(value.length / 4) * 4, "=");
  const raw = atob(padded);
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

function sameKey(a: ArrayBuffer | null | undefined, b: Uint8Array): boolean {
  if (!a || a.byteLength !== b.length) return false;
  const x = new Uint8Array(a);
  return x.every((v, i) => v === b[i]);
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
  const key = base64UrlToBytes(config.public_key);

  const reg = await navigator.serviceWorker.ready;
  let sub = await reg.pushManager.getSubscription();
  if (sub && !sameKey(sub.options?.applicationServerKey, key)) {
    await sub.unsubscribe();
    sub = null;
  }
  if (!sub) {
    try {
      sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    } catch {
      throw new Error("This device could not be set up for notifications. Please try again.");
    }
  }
  const json = sub.toJSON();
  if (!json.endpoint || !json.keys?.p256dh || !json.keys?.auth) {
    throw new Error("This device could not be set up for notifications. Please try again.");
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
  try {
    await api("/notifications/push/unsubscribe", { method: "POST", body: { endpoint: sub.endpoint }, toast: false });
  } catch {
    // still unsubscribe in the browser
  }
  await sub.unsubscribe();
}

/** Used at sign-out. Never throws and never waits more than about 3 seconds. */
export async function removeThisDevice(): Promise<void> {
  try {
    await Promise.race([removeNow().catch(() => undefined), new Promise<void>((r) => setTimeout(r, 3000))]);
  } catch {
    // ignore
  }
}
