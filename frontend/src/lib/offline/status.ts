// Is this phone connected? navigator.onLine is only a hint (it says "online" behind a dead router), so a request that
// fails to reach the server also marks us offline, and any answer from the server marks us online again.
// While offline a small request to the server's health check runs every few seconds, so the page recovers by itself.
import { useSyncExternalStore } from "react";

const HEALTH_URL = "/api/v1/health";
const PROBE_MS = 15_000;
const listeners = new Set<() => void>();
const comeBack = new Set<() => void>();
let failed = false;
let probe: ReturnType<typeof setInterval> | undefined;

export function isOnline(): boolean {
  return (typeof navigator === "undefined" || navigator.onLine !== false) && !failed;
}

let last = true;

/** Looks at the state again; tells listeners only when it really changed. */
function refresh() {
  const now = isOnline();
  if (now === last) return;
  last = now;
  listeners.forEach((l) => l());
  if (!now) startProbe();
  else {
    stopProbe();
    comeBack.forEach((fn) => { try { fn(); } catch { /* one listener must not stop the others */ } });
  }
}

/** Called by api(): true when the server answered (with anything), false when the request never got there. */
export function reportNetwork(reached: boolean): void {
  failed = !reached;
  refresh();
}

/** Runs `fn` each time the connection returns after being lost. */
export function onBackOnline(fn: () => void): () => void {
  comeBack.add(fn);
  return () => { comeBack.delete(fn); };
}

function startProbe() {
  if (probe || typeof window === "undefined") return;
  probe = setInterval(() => {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 8000);
    fetch(HEALTH_URL, { cache: "no-store", signal: ctl.signal })
      .then(() => reportNetwork(true))
      .catch(() => { /* still offline */ })
      .finally(() => clearTimeout(timer));
  }, PROBE_MS);
}

function stopProbe() {
  if (probe) clearInterval(probe);
  probe = undefined;
}

if (typeof window !== "undefined") {
  last = isOnline();
  if (!last) startProbe();
  // the browser's own word beats an old failed request: when it says we are back, try again
  window.addEventListener("online", () => { failed = false; refresh(); });
  window.addEventListener("offline", () => refresh());
}

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

/** True while the phone can reach the server. */
export function useOnline(): boolean {
  return useSyncExternalStore(subscribe, isOnline, () => true);
}
