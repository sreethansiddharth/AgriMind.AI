// The waiting queue: entries made without signal are kept on this phone (IndexedDB "queue" store, rows "<userId>:<id>") and
// sent when the signal returns.
//  - Five kinds only (mark a task done, irrigation record, expense or income, soil test, new plant case with photos).
//  - Every item has its own Idempotency-Key (a Plant Doctor case has one per step and per photo). The server answers a
//    repeated key with the first result, so a resend after a lost answer never makes a second record.
//  - Rows belong to one account: they are read, written and sent only for the account signed in on this tab, and they go the
//    same way as saved reads when the person signs out or another account signs in (see persist.ts).
//  - flush() sends oldest first, one at a time. Only one tab flushes at a time (Web Locks, else a lease in IndexedDB).
//    Network error or 401: stop, items stay. 429, 5xx: item waits and is tried later. Other 4xx: the item is "rejected" with
//    the server's own message and the next item is sent. A found "sending" item (the app was closed mid-send) goes back to waiting.
//  - Triggers: the `online` event, app start / sign-in (onAccountChange), the service worker's Background Sync message,
//    a retry timer and sendNow().
import { useSyncExternalStore } from "react";
import type { QueryClient } from "@tanstack/react-query";
import { api, ApiError, errorMessage } from "../api";
import { notify } from "../toast";
import { accountConfirmed, activeAccount, clearSavedData, onAccountChange, signOutPendingFast as signOutPending } from "./persist";
import { isOnline, onBackOnline } from "./status";
import * as store from "./store";

export type QueueKind = "task_done" | "irrigation" | "finance" | "soil_test" | "plant_case";
export type QueueStatus = "waiting" | "sending" | "rejected";
export type PlantStep = "case" | "photos" | "analysis";
export type QueuePhoto = { blob: Blob; name: string };

/** What each kind needs. `body` is the JSON the normal form would send. */
export type QueuePayload = {
  task_done: { taskId: string };
  irrigation: { fieldId: string; body: Record<string, unknown> };
  finance: { farmId: string; body: Record<string, unknown> };
  soil_test: { body: Record<string, unknown> };
  plant_case: { body: Record<string, unknown>; photos: QueuePhoto[] };
};

export type QueueItem<K extends QueueKind = QueueKind> = {
  id: string;
  userId: string;
  kind: K;
  payload: QueuePayload[K];
  label: string;                // what the person sees in the list ("Irrigation record, 12 Dec")
  key: string;                  // Idempotency-Key (plant_case: the base of the step keys)
  status: QueueStatus;
  error?: string;               // the server's own words, when rejected
  step?: PlantStep;             // plant_case: the step that runs next
  caseId?: string;              // plant_case: known after step 1
  uploaded?: number;            // plant_case: photos already stored on the server
  analysisTried?: boolean;      // plant_case: the last step was sent at least once
  attempts: number;
  retryAt?: number;             // not before this time (429, 5xx)
  rejectedAt?: number;          // when it was rejected (rejected rows expire after 30 days)
  capped?: boolean;             // rejected only because the server kept failing: "Send now" tries it again
  createdAt: number;
};

/** A refusal with a plain message for the person. The form is kept by the caller. */
export class QueueError extends Error { plain = true; }

export const MAX_PHOTOS = 6;
export const MAX_PHOTO_BYTES = 10 * 1024 * 1024;
const LOCK_NAME = "agrimind-queue-flush";
const SYNC_TAG = "agrimind-queue";
const LEASE_KEY = "queueLease";
const LEASE_MS = 30_000;
const RETRY_BASE_MS = 15_000;
const RETRY_MAX_MS = 5 * 60_000;
const NET_BASE_MS = 30_000;          // no connection / storage trouble: 30 s, doubling to 10 min
const NET_MAX_MS = 10 * 60_000;
const RETRY_AFTER_MAX_S = 3600;
const MAX_SERVER_FAILURES = 10;      // 5xx answers for one item, then it is rejected (Send now tries again)
const MAX_ITEMS = 50;
const MAX_PHOTO_TOTAL = 200 * 1024 * 1024;
const REJECTED_KEEP_MS = 30 * 24 * 60 * 60 * 1000;
const CHECK_TIMEOUT_MS = 60_000;      // "who is signed in" while holding the flush turn
const TOO_MANY_FAILURES = "The server could not take this yet. You can try Send now again, or discard it.";
const ROOM_MARGIN = 2 * 1024 * 1024;
const KINDS: readonly string[] = ["task_done", "irrigation", "finance", "soil_test", "plant_case"];

const rowKey = (userId: string, id: string) => `${userId}:${id}`;

function randomId(): string {
  try { return crypto.randomUUID().replace(/-/g, ""); } catch { /* old browser */ }
  return Array.from({ length: 4 }, () => Math.random().toString(36).slice(2, 10)).join("");
}

/** The keys a plant case uses (also for a first try made while online, so a retry from the queue is the same request). */
export const plantKeys = (key: string) => ({
  create: `${key}-c`,
  photo: (i: number) => `${key}-p${i}`,
  analysis: `${key}-a`,
});

// ---------------------------------------------------------------- memory copy for the screens

/** waiting = waiting or being sent, rejected = not accepted by the server (needs the person), count = both (everything unsent). */
type View = { items: QueueItem[]; waiting: number; rejected: number; count: number; sendNow: () => Promise<void>; discard: (id: string) => Promise<void> };
let items: QueueItem[] = [];
let view: View = makeView();
const listeners = new Set<() => void>();
let qc: QueryClient | null = null;
let channel: BroadcastChannel | null = null;
let loadSeq = 0;
let retryTimer: ReturnType<typeof setTimeout> | undefined;
let retryDue = 0;

function makeView(): View {
  const rejected = items.filter((i) => i.status === "rejected").length;
  return { items, waiting: items.length - rejected, rejected, count: items.length, sendNow, discard };
}

function setItems(next: QueueItem[]) {
  items = next;
  view = makeView();
  listeners.forEach((l) => l());
}

function sameItems(a: QueueItem[], b: QueueItem[]) {
  return a.length === b.length && a.every((x, i) => x.id === b[i].id && x.status === b[i].status && x.error === b[i].error
    && x.step === b[i].step && x.uploaded === b[i].uploaded && x.retryAt === b[i].retryAt && x.attempts === b[i].attempts);
}

function valid(v: unknown, user: string): v is QueueItem {
  const i = v as QueueItem | null;
  return !!i && typeof i === "object" && i.userId === user && typeof i.id === "string" && KINDS.includes(i.kind)
    && typeof i.key === "string" && typeof i.createdAt === "number"
    && (i.status === "waiting" || i.status === "sending" || i.status === "rejected");
}

async function readItems(user: string): Promise<QueueItem[]> {
  const rows = await store.list<QueueItem>("queue", `${user}:`);
  const now = Date.now();
  const keep: QueueItem[] = [];
  const doomed: string[] = [];
  for (const r of rows) {
    const v = r.value;
    // unreadable rows and rejected rows older than 30 days are removed
    if (!valid(v, user) || (v.status === "rejected" && now - (v.rejectedAt ?? v.createdAt) > REJECTED_KEEP_MS)) doomed.push(r.key);
    else keep.push(v);
  }
  if (doomed.length && activeAccount() === user) {
    for (const k of doomed) void store.del("queue", k).catch(() => undefined);
  }
  return keep.sort((a, b) => a.createdAt - b.createdAt || (a.id < b.id ? -1 : 1));
}

/** Reads the signed-in account's rows again. Never throws. */
async function reload(): Promise<void> {
  const mine = ++loadSeq;
  const user = activeAccount();
  if (!user) { if (items.length) setItems([]); return; }
  try {
    const next = await readItems(user);
    if (mine !== loadSeq || activeAccount() !== user) return;   // the account changed while reading
    if (!sameItems(items, next)) setItems(next);
  } catch {
    // IndexedDB blocked: keep what is shown
  }
}

function changed() {
  void reload();
  try { channel?.postMessage({ type: "changed" }); } catch { /* the other tabs look again when they come to the front */ }
}

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
const snapshot = () => view;

/** Waiting entries of this phone for the signed-in account: { items, count, sendNow, discard(id) }. */
export function useQueue(): View {
  return useSyncExternalStore(subscribe, snapshot, snapshot);
}

/** Entries not sent yet (waiting, being sent, or rejected) of the signed-in account, read from IndexedDB. Throws when it cannot be read. */
export async function countPending(): Promise<number> {
  const user = activeAccount();
  if (!user) return 0;
  return (await readItems(user)).length;   // every stored row is still unsent
}

/** The same, split: waiting (or being sent) and rejected. Throws when it cannot be read. */
export async function countByState(): Promise<{ waiting: number; rejected: number }> {
  const user = activeAccount();
  if (!user) return { waiting: 0, rejected: 0 };
  const rows = await readItems(user);
  const rejected = rows.filter((i) => i.status === "rejected").length;
  return { waiting: rows.length - rejected, rejected };
}

// ---------------------------------------------------------------- adding

function roomFor(bytes: number): Promise<void> {
  return (async () => {
    let est: StorageEstimate | undefined;
    try { est = await navigator.storage?.estimate?.(); } catch { est = undefined; }
    if (est?.quota != null && est.usage != null && est.quota - est.usage < bytes * 1.25 + ROOM_MARGIN) {
      throw new QueueError("There is not enough space on this phone to keep these photos. Free some space or remove a photo, then try again.");
    }
  })();
}

function checkPhotos(photos: unknown): QueuePhoto[] {
  const list = Array.isArray(photos) ? (photos as QueuePhoto[]) : [];
  if (list.length === 0) throw new QueueError("Add at least one photo of the plant.");
  if (list.length > MAX_PHOTOS) throw new QueueError(`You can keep at most ${MAX_PHOTOS} photos in a waiting plant check.`);
  for (const p of list) {
    if (!(p?.blob instanceof Blob)) throw new QueueError("One of the photos could not be read. Choose it again.");
    if (p.blob.size > MAX_PHOTO_BYTES) throw new QueueError(`"${p.name || "A photo"}" is larger than 10 MB. Choose a smaller photo.`);
  }
  return list;
}

/** Where a plant case has got to: the step that runs next and what the server already holds. */
export type PlantProgress = { step?: PlantStep; caseId?: string; uploaded?: number; analysisTried?: boolean };

/** Keeps an entry on the phone until it can be sent. Throws QueueError (plain message) when it cannot be kept: nothing is stored then.
 *  `resume` is for a plant case that was partly sent: it goes on from there, with the same keys. */
export async function enqueue<K extends QueueKind>(kind: K, payload: QueuePayload[K], label: string,
  opts: { key?: string; resume?: PlantProgress } = {}): Promise<QueueItem<K>> {
  const user = activeAccount();
  if (!user) throw new QueueError("Sign in to keep entries on this phone.");
  if (!KINDS.includes(kind)) throw new QueueError("This kind of entry cannot wait for a signal.");
  if (kind === "plant_case") {
    const photos = checkPhotos((payload as QueuePayload["plant_case"]).photos);
    await roomFor(photos.reduce((n, p) => n + p.blob.size, 0));
  }
  const item: QueueItem<K> = {
    id: randomId(), userId: user, kind, payload, label, key: opts.key ?? randomId(), status: "waiting", attempts: 0, createdAt: Date.now(),
    ...(kind === "plant_case" ? { step: "case" as PlantStep, uploaded: 0, ...opts.resume } : {}),
  };
  const key = rowKey(user, item.id);
  try {
    const existing = await readItems(user);
    if (existing.length >= MAX_ITEMS) throw new QueueError(`${MAX_ITEMS} changes are already waiting on this phone. Send or discard some before adding more.`);
    if (kind === "plant_case") {
      const have = existing.reduce((n, i) => n + (i.kind === "plant_case" ? ((i.payload as QueuePayload["plant_case"]).photos ?? []).reduce((m, p) => m + (p.blob?.size ?? 0), 0) : 0), 0);
      const add = (payload as QueuePayload["plant_case"]).photos.reduce((n, p) => n + p.blob.size, 0);
      if (have + add > MAX_PHOTO_TOTAL) throw new QueueError("The photos waiting on this phone already take 200 MB. Send or discard some before adding more.");
    }
    // another tab may have signed somebody else in: nothing is written for an account that is no longer the one on the phone
    if ((await store.get<string>("meta", "lastAccount")) !== user) throw new QueueError("Sign in again to keep entries on this phone.");
    await store.put("queue", key, item);
  } catch (e) {
    if (e instanceof QueueError) throw e;
    throw new QueueError("This phone could not keep the entry (storage is full or blocked). Your form is kept, so you can try again.");
  }
  if (activeAccount() !== user) {   // signed out while writing: the row must not stay behind
    void store.del("queue", key).catch(() => undefined);
    throw new QueueError("You were signed out, so the entry was not kept.");
  }
  changed();
  askForBackgroundSync();
  scheduleRetry(RETRY_BASE_MS);
  return item;
}

/** Tries `send` now (not at all when already known to be offline). Only "no connection" (status 0) queues; any answer from the server is returned, or thrown as before.
 *  `send` gets the Idempotency-Key: use it as the request's key and a queued resend is the same request, never a second record. */
export async function submitOrQueue<K extends QueueKind, T>(
  kind: K, payload: QueuePayload[K], label: string, send: (key: string) => Promise<T>,
): Promise<{ queued: false; result: T } | { queued: true; item: QueueItem<K> }> {
  const key = randomId();
  // already known to be offline: keep it at once instead of making the person wait for a request to give up
  if (!isOnline()) return { queued: true, item: await enqueue(kind, payload, label, { key }) };
  try {
    return { queued: false, result: await send(key) };
  } catch (e) {
    if (e instanceof ApiError && e.status === 0) return { queued: true, item: await enqueue(kind, payload, label, { key }) };
    throw e;
  }
}

/** Removes a waiting or rejected entry (and its photos) for good. */
export async function discard(id: string): Promise<void> {
  const user = activeAccount();
  if (!user) return;
  try {
    const key = rowKey(user, id);
    // it may have started to go while the person was deciding: deleting it then would not stop it reaching the server
    if ((await store.get<QueueItem>("queue", key))?.status === "sending") {
      notify({ tone: "info", key: "queue-sending", title: "This entry is being sent", description: "It could not be discarded." });
    } else await store.del("queue", key);
  } catch { /* blocked: it stays listed */ }
  changed();
}

// ---------------------------------------------------------------- one flush at a time, across tabs

const me = randomId();

async function withLease<T>(work: () => Promise<T>): Promise<T | undefined> {
  const take = () => store.modify<{ owner: string; until: number }>("meta", LEASE_KEY,
    (old) => (!old || old.until < Date.now() || old.owner === me ? { owner: me, until: Date.now() + LEASE_MS } : store.SKIP), true);
  if (!(await take().catch(() => false))) return undefined;
  const renew = setInterval(() => { void take().catch(() => undefined); }, LEASE_MS / 3);
  try {
    return await work();
  } finally {
    clearInterval(renew);
    void store.modify<{ owner: string; until: number }>("meta", LEASE_KEY, (old) => (old?.owner === me ? { owner: me, until: 0 } : store.SKIP)).catch(() => undefined);
  }
}

type Locked<T> = { ran: true; value: T } | { ran: false };

async function exclusively<T>(work: () => Promise<T>): Promise<Locked<T>> {
  const locks = (navigator as Navigator & { locks?: LockManager }).locks;
  if (locks?.request) {
    // Web Locks exist: they are the only turn-taker, and an error from `work` is never answered by trying the lease
    return locks.request(LOCK_NAME, { ifAvailable: true }, async (lock) => (lock ? { ran: true as const, value: await work() } : { ran: false as const }));
  }
  const out = await withLease(async () => ({ ran: true as const, value: await work() }));
  return out ?? { ran: false };
}

// ---------------------------------------------------------------- sending

type Outcome = "done" | "rejected" | "retry" | "limited" | "network" | "auth" | "gone" | "storage";

class Gone extends Error {}

/** Changes a stored row. Throws Gone when the row is gone (discarded, or wiped by a sign-out): then nothing is written.
 *  Any other error is a storage error. */
async function patch(item: QueueItem, change: Partial<QueueItem>): Promise<void> {
  const ok = await store.modify<QueueItem>("queue", rowKey(item.userId, item.id), (old) => (old ? { ...old, ...change } : store.SKIP));
  if (!ok) throw new Gone();
  Object.assign(item, change);
}

const retryDelay = (attempts: number) => Math.min(RETRY_MAX_MS, RETRY_BASE_MS * 2 ** Math.max(0, attempts - 1));
const backoff = (failures: number) => Math.min(NET_MAX_MS, NET_BASE_MS * 2 ** Math.max(0, failures - 1));
const slowDown = new Map<QueueKind, number>();   // kinds the server told us to slow down for, until when (a 429 holds every item of that kind)
let netFailures = 0;       // runs that ended without reaching the server
let storageFailures = 0;   // runs that ended because the phone's storage failed

function isRetryLater(e: ApiError): boolean {
  return e.status === 408 || e.status === 425 || (e.status === 403 && e.code === "csrf_failed");
}

async function runItem(item: QueueItem): Promise<void> {
  const common = { toast: false as const };
  switch (item.kind) {
    case "task_done": {
      const p = item.payload as QueuePayload["task_done"];
      await api(`/tasks/${encodeURIComponent(p.taskId)}`, { method: "PATCH", body: { status: "done" }, idempotencyKey: item.key, ...common });
      return;
    }
    case "irrigation": {
      const p = item.payload as QueuePayload["irrigation"];
      await api(`/irrigation/fields/${encodeURIComponent(p.fieldId)}/records`, { body: p.body, idempotencyKey: item.key, ...common });
      return;
    }
    case "finance": {
      const p = item.payload as QueuePayload["finance"];
      await api(`/farms/${encodeURIComponent(p.farmId)}/finance`, { body: p.body, idempotencyKey: item.key, ...common });
      return;
    }
    case "soil_test": {
      const p = item.payload as QueuePayload["soil_test"];
      await api("/soil-tests", { body: p.body, idempotencyKey: item.key, ...common });
      return;
    }
    case "plant_case": {
      const p = item.payload as QueuePayload["plant_case"];
      if ((item.step ?? "case") === "case") {
        const made = await api<{ id: string }>("/disease-cases", { body: p.body, idempotencyKey: plantKeys(item.key).create, ...common });
        await patch(item, { caseId: made.id, step: "photos", uploaded: 0 });   // the case exists now: never create it again
      }
      await sendPlantSteps(item.key, p.photos, item, (change) => patch(item, change), common);
      return;
    }
  }
}

/** Everything after the case exists: the photos one by one, then the analysis, each with its own key. The queue and the Plant
 *  Doctor's online path both use this, so a resend of either is the same requests. `save` must also change `at`. */
export async function sendPlantSteps(key: string, photos: QueuePhoto[], at: PlantProgress, save: (change: PlantProgress) => unknown,
  opts: { toast?: false; onStage?: (step: PlantStep) => void } = {}): Promise<void> {
  const keys = plantKeys(key);
  const common = opts.toast === false ? { toast: false as const } : {};
  if (at.step === "photos") {
    opts.onStage?.("photos");
    for (let i = at.uploaded ?? 0; i < photos.length; i++) {   // same order as taken
      const form = new FormData();
      form.append("files", photos[i].blob, photos[i].name || `photo-${i + 1}.jpg`);
      form.append("is_followup", "false");
      await api(`/disease-cases/${at.caseId}/attachments`, { form, idempotencyKey: keys.photo(i), ...common });
      await save({ uploaded: i + 1 });
    }
    await save({ step: "analysis" });
  }
  if (at.step === "analysis") {
    opts.onStage?.("analysis");
    const tried = at.analysisTried === true;
    await save({ analysisTried: true });
    try {
      await api("/crop-scans", { body: { case_id: at.caseId }, idempotencyKey: keys.analysis, ...common });
    } catch (e) {
      // the first try may have reached the server and lost its answer: the analysis then already runs (or ran)
      if (!(tried && e instanceof ApiError && (e.code === "scan_in_progress" || e.code === "no_new_photos"))) throw e;
    }
  }
}

/** Sends one item and records the result. Never throws. */
async function sendItem(item: QueueItem): Promise<Outcome> {
  try {
    await patch(item, { status: "sending", error: undefined });
    changed();   // the list must say "Sending now" (and switch Discard off) while it goes, not only afterwards
  } catch (e) {
    return e instanceof Gone ? "gone" : "storage";   // a missing row is skipped; a storage error stops the run (no loop)
  }
  try {
    await runItem(item);
  } catch (e) {
    try {
      if (e instanceof Gone) return "gone";
      if (!(e instanceof ApiError)) {   // a storage error inside the steps
        await patch(item, { status: "waiting" });
        return "storage";
      }
      if (e.status === 0) { await patch(item, { status: "waiting" }); return "network"; }
      if (e.status === 401) { await patch(item, { status: "waiting" }); return "auth"; }
      if (e.status === 429) {   // the server asked us to slow down: honour Retry-After, and no more of this kind in this run
        const wait = Math.min(RETRY_AFTER_MAX_S, Math.max(1, e.retryAfter ?? RETRY_BASE_MS / 1000));
        slowDown.set(item.kind, Date.now() + wait * 1000);
        await patch(item, { status: "waiting", retryAt: Date.now() + wait * 1000 });
        return "limited";
      }
      if (e.status >= 500) {
        const attempts = item.attempts + 1;
        if (attempts >= MAX_SERVER_FAILURES) {
          await patch(item, { status: "rejected", error: TOO_MANY_FAILURES, attempts, capped: true, rejectedAt: Date.now(), retryAt: undefined });
          return "rejected";
        }
        await patch(item, { status: "waiting", attempts, retryAt: Date.now() + retryDelay(attempts) });
        return "retry";
      }
      if (isRetryLater(e)) {
        await patch(item, { status: "waiting", retryAt: Date.now() + RETRY_BASE_MS });
        return "retry";
      }
      await patch(item, { status: "rejected", error: errorMessage(e), rejectedAt: Date.now() });
      return "rejected";
    } catch (inner) {
      return inner instanceof Gone ? "gone" : "storage";
    }
  }
  try { await store.del("queue", rowKey(item.userId, item.id)); } catch { /* it is sent: a leftover row is resent with the same keys, which is harmless */ }
  return "done";
}

let flushing: Promise<void> | null = null;

/** Sends what is waiting, oldest first. Several calls at once share one run. Never throws. */
export function flush(): Promise<void> {
  if (!flushing) flushing = runFlush().catch(() => undefined).finally(() => { flushing = null; });
  return flushing;
}

async function runFlush(): Promise<void> {
  const user = activeAccount();
  if (!user || signOutPending()) return;
  if (typeof navigator !== "undefined" && navigator.onLine === false) return;
  const turn = await exclusively(() => sendAll(user));
  if (!turn.ran) scheduleRetry(10_000);   // another tab is sending: look again soon in case it ended before our items were added
}

/** Is the server's session really this account? The cookie is shared by every tab and may belong to somebody else by now. */
async function confirmAccount(user: string): Promise<"same" | "other" | "network" | "auth"> {
  try {
    const who = await api<{ id?: unknown }>("/auth/me", { toast: false, timeoutMs: CHECK_TIMEOUT_MS });
    if (!who || typeof who.id !== "string") return "network";
    if (who.id === user) { void accountConfirmed(user); return "same"; }
  } catch (e) {
    return e instanceof ApiError && e.status === 401 ? "auth" : "network";
  }
  // Somebody else is signed in on this phone: nothing of this account is sent. Everything saved goes, as after a sign-out.
  await clearSavedData();
  try { qc?.clear(); } catch { /* the reload below drops the memory anyway */ }
  try { window.location.reload(); } catch { /* the next start shows the right account */ }
  return "other";
}

async function sendAll(user: string): Promise<void> {
  let sent = 0;
  const rejected: QueueItem[] = [];
  let stoppedBy: Outcome | "other" | null = null;
  try {
    // we hold the turn, so nobody else is sending: a "sending" row is the leftover of a closed app
    for (const row of await readItems(user)) {
      if (row.status === "sending") await store.modify<QueueItem>("queue", rowKey(user, row.id), (o) => (o ? { ...o, status: "waiting" } : store.SKIP));
    }
    for (;;) {
      if (activeAccount() !== user || (navigator.onLine === false) || signOutPending()) break;
      const now = Date.now();
      const next = (await readItems(user)).find((i) => i.status === "waiting" && (i.retryAt ?? 0) <= now && (slowDown.get(i.kind) ?? 0) <= now);
      if (!next) break;
      const who = await confirmAccount(user);   // before every item: never send under another account's session
      if (who !== "same") { stoppedBy = who === "other" ? "other" : who; break; }
      if (activeAccount() !== user) break;
      const out = await sendItem(next);
      changed();
      if (out !== "network" && out !== "storage" && out !== "gone") netFailures = 0;
      if (out === "done") sent++;
      else if (out === "rejected") rejected.push(next);
      else if (out === "limited") netFailures = 0;
      else if (out === "network" || out === "auth" || out === "storage") { stoppedBy = out; break; }
      else if (out === "gone") { if (activeAccount() !== user) break; }
    }
  } catch {
    stoppedBy = "storage";   // reading or resetting rows failed: stop, try again later (backoff)
  }
  changed();
  if (stoppedBy === "other") return;   // everything was wiped and the page reloads
  if (stoppedBy === "storage") storageFailures++; else storageFailures = 0;
  if (stoppedBy === "network") netFailures++;
  if (activeAccount() === user) {
    if (sent > 0) {
      notify({ tone: "success", key: "queue-sent", title: `${sent} waiting ${sent === 1 ? "change was" : "changes were"} sent` });
      try { void qc?.invalidateQueries(); } catch { /* nothing to refresh */ }
    }
    if (rejected.length > 0) {
      const first = rejected[0];
      notify({ tone: "warning", key: "queue-rejected", duration: 10000,
        title: rejected.length === 1 ? "A waiting change was not accepted" : `${rejected.length} waiting changes were not accepted`,
        description: `${first.label}: ${first.error ?? "The server did not accept it."}` });
    }
    // anything still waiting is tried again later
    try {
      if (stoppedBy === "storage") scheduleRetry(backoff(storageFailures));
      else if (stoppedBy === "network") scheduleRetry(backoff(netFailures));
      else if (stoppedBy !== "auth") {
        const waiting = (await readItems(user)).filter((i) => i.status === "waiting" && i.retryAt);
        if (waiting.length) scheduleRetry(Math.max(2_000, Math.min(...waiting.map((i) => i.retryAt as number)) - Date.now()));
      }
    } catch { scheduleRetry(backoff(++storageFailures)); }
  }
}

function scheduleRetry(ms: number) {
  const at = Date.now() + ms;
  if (retryTimer && retryDue <= at) return;   // an earlier try is already planned
  if (retryTimer) clearTimeout(retryTimer);
  retryDue = at;
  retryTimer = setTimeout(() => { retryTimer = undefined; retryDue = 0; void flush(); }, ms);
}

/** "Send now": tries every waiting item at once (also those told to wait or given up on after server errors), and says so when
 *  there is still no signal. */
export async function sendNow(): Promise<void> {
  const user = activeAccount();
  if (!user) return;
  if (navigator.onLine === false) {
    notify({ tone: "info", key: "queue-nosignal", title: "No signal yet", description: "Your changes are kept on this phone and will be sent when the signal returns." });
    return;
  }
  netFailures = 0; storageFailures = 0; slowDown.clear();
  try {
    for (const row of await readItems(user)) {
      const revive = row.status === "rejected" && row.capped;
      if ((row.status === "waiting" && (row.retryAt || row.attempts)) || revive) {
        await store.modify<QueueItem>("queue", rowKey(user, row.id), (o) => (o
          ? { ...o, status: "waiting", retryAt: undefined, attempts: 0, capped: false, error: o.capped ? undefined : o.error, rejectedAt: o.capped ? undefined : o.rejectedAt }
          : store.SKIP)).catch(() => false);
      }
    }
    changed();
  } catch { /* blocked: flush still tries */ }
  await flush();
  if (!isOnline()) notify({ tone: "info", key: "queue-nosignal", title: "Could not reach the server", description: "Your changes are kept and will be sent when the signal returns." });
}

// ---------------------------------------------------------------- Background Sync and start-up

function askForBackgroundSync() {
  try {
    if (!("serviceWorker" in navigator)) return;
    void navigator.serviceWorker.getRegistration().then((reg) => {
      const sync = (reg as (ServiceWorkerRegistration & { sync?: { register(tag: string): Promise<void> } }) | undefined)?.sync;
      return sync?.register(SYNC_TAG);
    }).catch(() => undefined);
  } catch { /* not supported: the other triggers are enough */ }
}

/** Call once from main.tsx. */
export function startQueue(client: QueryClient): void {
  qc = client;
  // start and sign-in (and every change of account): show this account's rows, and send them
  onAccountChange(() => {
    void reload().then(() => { if (activeAccount()) { void flush(); askForBackgroundSync(); } });
  });
  window.addEventListener("online", () => { void flush(); });
  onBackOnline(() => { void flush(); });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") void reload(); });
  try {
    if (typeof BroadcastChannel !== "undefined") {
      channel = new BroadcastChannel("agrimind-queue");
      channel.onmessage = (e) => { if (e.data?.type === "changed") void reload(); };
    }
  } catch { channel = null; }
  try {
    // Background Sync wakes the service worker, which asks an open window to send
    navigator.serviceWorker?.addEventListener("message", (e: MessageEvent) => { if (e.data?.type === "flush-queue") void flush(); });
  } catch { /* no service worker */ }
}
