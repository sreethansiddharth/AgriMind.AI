// Typed fetch wrapper. Auth uses HttpOnly cookies set by the API (no tokens in localStorage);
// unsafe requests carry the double-submit CSRF header.
// Every save/delete/upload shows a toast (lib/actionMessages.ts), and failures show an error toast, site-wide.

import { isQuietError, successMessage } from "./actionMessages";
import { sessionEnded } from "./offline/persist";
import { API_BASE, reportNetwork } from "./offline/status";
import { notify } from "./toast";

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;
  /** Seconds the server asked us to wait (Retry-After header or details.retry_after), when it did. */
  retryAfter?: number;
  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

const BASE = API_BASE;

/** Something that must happen before any other request (finishing an offline sign-out): set by lib/auth.tsx. */
let gate: (() => Promise<void>) | null = null;
export function setRequestGate(fn: () => Promise<void>) { gate = fn; }

function csrfToken(): string | undefined {
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith("am_csrf="))
    ?.split("=")[1];
}

/** How long a request that must not hang (queued entries, forms, photo uploads) may take before it counts as no connection. */
const TIMEOUT_MS = 60_000;
const UPLOAD_TIMEOUT_MS = 180_000;
const UPLOAD_TIMEOUT_MAX_MS = 30 * 60_000;

/** An upload gets longer the bigger it is (allowing about 2 KB a second), so a very slow signal does not abort the same photo for ever
 *  and hold up every entry waiting behind it. */
function uploadTimeout(form: FormData): number {
  let bytes = 0;
  form.forEach((value) => { if (value instanceof Blob) bytes += value.size; });
  return Math.min(UPLOAD_TIMEOUT_MS + Math.ceil(bytes / 2), UPLOAD_TIMEOUT_MAX_MS);
}

/** ok: new cookies issued. rejected: the server said no (401/403): the session is really gone. unreachable: no answer.
 *  failed: the server answered with something else (5xx). In the last two we do not know, so the session is treated as still there. */
type Refresh = "ok" | "rejected" | "unreachable" | "failed";
let refreshing: Promise<Refresh> | null = null;

function refreshSession(): Promise<Refresh> {
  if (!refreshing) {
    const token = csrfToken();
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS);
    refreshing = fetch(`${BASE}/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: token ? { "X-CSRF-Token": token } : {},
      signal: ctl.signal,
    })
      .then((r): Refresh => (r.ok || r.status === 409 ? "ok" : r.status === 401 || r.status === 403 ? "rejected" : "failed"))
      .catch((): Refresh => "unreachable")
      .finally(() => {
        clearTimeout(timer);
        setTimeout(() => (refreshing = null), 0);
      });
  }
  return refreshing;
}

type Options = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  form?: FormData;
  headers?: Record<string, string>;
  query?: Record<string, string | number | boolean | undefined | null>;
  /** Toast override for this call: false = no toasts, or a custom success message. */
  toast?: false | { title: string; description?: string };
  /** Sent as the Idempotency-Key header: the server answers a repeated key with the first result instead of doing the work again. */
  idempotencyKey?: string;
  /** Give up after this long and treat it as no connection. Requests with an idempotencyKey (safe to send again) have one anyway. */
  timeoutMs?: number;
};

export async function api<T = any>(path: string, opts: Options = {}): Promise<T> {
  const method = opts.method ?? (opts.body !== undefined || opts.form ? "POST" : "GET");
  try {
    const out = await request<T>(path, opts);
    if (method !== "GET" && opts.toast !== false) {
      const msg = opts.toast ?? successMessage(method, path);
      if (msg) notify({ tone: "success", key: `ok:${msg.title}`, ...msg });
    }
    return out;
  } catch (e) {
    if (opts.toast !== false) toastFailure(e, method, path, !!opts.idempotencyKey);
    throw e;
  }
}

// Error codes the server uses when the session itself is gone (see get_auth in backend/app/core/deps.py).
export const SESSION_ERROR_CODES = new Set(["not_authenticated", "session_revoked", "account_inactive"]);

function toastFailure(e: unknown, method: string, path: string, canWait = false) {
  if (!(e instanceof ApiError) || isQuietError(method, path)) return;
  if (e.status === 0) {
    if (method === "GET" || canWait) return;  // entries that can wait are kept on the phone and say so themselves; the offline bar already says so; page loads show their own "needs a signal" note
    notify({ tone: "error", key: "offline", title: "You're offline", description: e.message, duration: 8000 });
  } else if (e.status === 401 && SESSION_ERROR_CODES.has(e.code)) {
    if (method !== "GET") notify({ tone: "warning", key: "session", title: "Please sign in again", description: "Your session has ended." });
  } else if (method !== "GET") {
    // Any other 401 (a wrong login code or password) shows the server's own message.
    notify({ tone: "error", title: e.status === 422 ? "Please check the details" : "That didn't work", description: errorMessage(e), duration: 8000 });
  } else if (e.status >= 500) {
    // Page loads show their own error panel; one toast is enough to flag a server problem.
    notify({ tone: "error", key: "server", title: "Something went wrong on our side", description: "Please try again in a moment.", duration: 8000 });
  }
}

const NO_CONNECTION = "No connection. Check your internet and try again.";

async function request<T = any>(path: string, opts: Options = {}, retry = true): Promise<T> {
  const limit = opts.timeoutMs ?? (opts.idempotencyKey ? (opts.form ? uploadTimeout(opts.form) : TIMEOUT_MS) : undefined);
  const ctl = limit ? new AbortController() : null;
  const timer = ctl ? setTimeout(() => ctl.abort(), limit) : undefined;
  try {
    return await exchange<T>(path, opts, retry, ctl?.signal);
  } catch (e) {
    // the time ran out, also while the answer was still coming in: the same as no connection (the key makes a resend safe)
    if (ctl?.signal.aborted && !(e instanceof ApiError)) {
      reportNetwork(false);
      throw new ApiError(0, "network_error", NO_CONNECTION);
    }
    throw e;
  } finally {
    if (timer) clearTimeout(timer);
  }
}

async function exchange<T>(path: string, opts: Options, retry: boolean, signal?: AbortSignal): Promise<T> {
  if (gate && !path.startsWith("/auth/logout")) await gate();
  const method = opts.method ?? (opts.body !== undefined || opts.form ? "POST" : "GET");
  const headers: Record<string, string> = { ...opts.headers };
  if (opts.idempotencyKey) headers["Idempotency-Key"] = opts.idempotencyKey;
  if (method !== "GET") {
    const token = csrfToken();
    if (token) headers["X-CSRF-Token"] = token;
  }
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  let url = BASE + path;
  if (opts.query) {
    const qs = new URLSearchParams();
    Object.entries(opts.query).forEach(([k, v]) => v !== undefined && v !== null && v !== "" && qs.set(k, String(v)));
    if ([...qs].length) url += `?${qs}`;
  }
  let res: Response;
  try {
    res = await fetch(url, { method, headers, body, credentials: "include", signal });
    reportNetwork(true);
  } catch {
    reportNetwork(false);
    throw new ApiError(0, "network_error", NO_CONNECTION);
  }
  if (res.status === 401 && retry && !path.startsWith("/auth/login") && !path.startsWith("/auth/refresh")) {
    const data = await res.clone().json().catch(() => null);
    if (data?.error?.code === "not_authenticated") {
      const refreshed = await refreshSession();
      if (refreshed === "ok") return request<T>(path, opts, false);
      if (refreshed === "unreachable" || refreshed === "failed") {
        // could not ask the server: not a signed-out session. Only no answer at all means there is no connection.
        if (refreshed === "unreachable") reportNetwork(false);
        throw new ApiError(0, "network_error", NO_CONNECTION);
      }
    }
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    const err = data?.error;
    // the session itself is gone (not a wrong password): the saved copy of this account's data must not stay on the phone
    if (res.status === 401 && SESSION_ERROR_CODES.has(err?.code) && !path.startsWith("/auth/login")) sessionEnded();
    const failure = new ApiError(res.status, err?.code ?? "error", err?.message ?? "Something went wrong. Please try again.", err?.details ?? {});
    const wait = Number(res.headers.get("retry-after") ?? failure.details.retry_after);
    if (Number.isFinite(wait) && wait >= 0) failure.retryAfter = wait;
    throw failure;
  }
  if (res.status === 204) return undefined as T;
  const ctype = res.headers.get("content-type") ?? "";
  if (path === "/auth/me") {
    // A sign-in page of a Wi-Fi hotspot answers 200 with HTML: that is "no connection", never "somebody else's answer".
    let body: unknown;
    try {
      if (!ctype.includes("application/json")) throw new Error("not json");
      body = await res.json();
    } catch {
      reportNetwork(false);
      throw new ApiError(0, "network_error", NO_CONNECTION);
    }
    return body as T;
  }
  return (ctype.includes("application/json") ? await res.json() : ((await res.blob()) as unknown)) as T;
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.code === "validation_error") {
      const fields = (e.details.fields as { field: string; message: string }[] | undefined) ?? [];
      if (fields.length) return fields.map((f) => `${f.field.replace(/_/g, " ")}: ${f.message}`).join("; ");
    }
    return e.message;
  }
  if (e instanceof Error && (e as Error & { plain?: boolean }).plain) return e.message;   // QueueError: already in plain words
  return "Something went wrong. Please try again.";
}
