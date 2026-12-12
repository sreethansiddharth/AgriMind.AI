// Is this phone connected? navigator.onLine is only a hint (it says "online" behind a dead router), so requests that fail to
// reach the server count too: ONE failed request does not make the app "offline" (the normal retries handle a blip), two in a
// row do, as does navigator.onLine === false. Any answer from the server marks us online again.
// After the first failure a check of the server's health page runs soon; while offline it repeats every few seconds, so the
// page recovers by itself.
import { useSyncExternalStore } from "react";

/** The API's address, used by api() and by the health check below. */
export const API_BASE = "/api/v1";
const HEALTH_URL = `${API_BASE}/health`;
const FIRST_PROBE_MS = 3_000;
const PROBE_MS = 15_000;
const FAILURES_FOR_OFFLINE = 2;
const listeners = new Set<() => void>();
const comeBack = new Set<() => void>();
let failures = 0;
let probe: ReturnType<typeof setInterval> | undefined;
let soon: ReturnType<typeof setTimeout> | undefined;

export function isOnline(): boolean {
  return (typeof navigator === "undefined" || navigator.onLine !== false) && failures < FAILURES_FOR_OFFLINE;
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

/** Called by api(): true when the server answered (with anything usable), false when the request never got there. */
export function reportNetwork(reached: boolean): void {
  if (reached) {
    failures = 0;
    if (soon) clearTimeout(soon);
    soon = undefined;
  } else {
    failures += 1;
    if (failures === 1 && !soon && typeof window !== "undefined") soon = setTimeout(() => { soon = undefined; void check(); }, FIRST_PROBE_MS);
  }
  refresh();
}

/** Runs `fn` each time the connection returns after being lost. */
export function onBackOnline(fn: () => void): () => void {
  comeBack.add(fn);
  return () => { comeBack.delete(fn); };
}

async function check() {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 8000);
  try {
    await fetch(HEALTH_URL, { cache: "no-store", signal: ctl.signal });
    reportNetwork(true);
  } catch {
    reportNetwork(false);
  } finally {
    clearTimeout(timer);
  }
}

function startProbe() {
  if (probe || typeof window === "undefined") return;
  probe = setInterval(() => { void check(); }, PROBE_MS);
}

function stopProbe() {
  if (probe) clearInterval(probe);
  probe = undefined;
}

if (typeof window !== "undefined") {
  last = isOnline();
  if (!last) startProbe();
  // the browser's own word beats old failed requests: when it says we are back, try again
  window.addEventListener("online", () => { failures = 0; refresh(); });
  window.addEventListener("offline", () => refresh());
}

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

/** True while the phone can reach the server. */
export function useOnline(): boolean {
  return useSyncExternalStore(subscribe, isOnline, () => true);
}
