// Saves what the signed-in person has looked at, on this phone, per account, and puts it back at the next start.
//  - Only the successful results of the query keys in SAVED_KEYS are written (first element of the key). Nothing else:
//    no notifications, admin, shop, support, sessions, push devices or tickets.
//  - Rows are keyed "<userId>:reads"; "lastAccount" in the meta store says whose data may be shown at start. It is read back
//    only once we know who is signed in (online: the answer of /auth/me, offline: the saved copy of it).
//  - A row is only written when lastAccount is still this tab's account and the snapshot's own `me` is that account (another
//    tab may have signed somebody else in), and only read when the row's saved `me` is the account that is signing in.
//  - Saved data is thrown away 7 days after the server last confirmed the account (/auth/me answered while online); saves made
//    while offline do not start the 7 days again.
//  - Signing out, "sign out everywhere", deleting the account, an expired session (401) or a different account signing in
//    remove every saved row that does not belong to the account that stays (and, for an expired session, the waiting entries
//    of that account are kept for 7 days). Other tabs are told through a BroadcastChannel and stop saving.
//  - Nothing here ever throws into the screen: when IndexedDB is missing, blocked or full the app works as before and
//    says so once.
import { dehydrate, hydrate, type DehydratedState, type QueryClient } from "@tanstack/react-query";
import { notify } from "../toast";
import { onBackOnline } from "./status";
import * as store from "./store";

/** The only queries that are saved (first element of the key). */
export const SAVED_KEYS: ReadonlySet<string> = new Set([
  "me", "farms", "farm", "tasks", "soil", "irrigation", "finance", "dashboard", "weather", "crops", "timeline", "members", "cases",
  "market-prices", "market-filters",
]);

const SAVE_DELAY_MS = 1500;
const DAY_MS = 24 * 60 * 60 * 1000;
const KEEP_QUEUE_MS = 7 * DAY_MS;
const RETAIN_MS = 7 * DAY_MS;   // saved reads are dropped this long after the server last confirmed the account
const MAX_MARKET_QUERIES = 8;   // one per filter choice: keep the latest few only
const GIVE_UP_MS = 4000;        // a stuck database must never hold up sign-in or sign-out
const SIGNOUT_FLAG = "am_signout_pending";

type Saved = { v: 1; savedAt: number; state: DehydratedState };
type Confirmed = { userId: string; at: number };
type TabMessage = { type: "signed-in"; userId: string } | { type: "signed-out"; userId?: string | null };

let client: QueryClient | null = null;
let current: string | null = null;     // the account whose data is in memory and is being saved
let hydratedFor: string | null = null;
let suspended = true;                  // nothing is written until an account is known
let ended = false;                     // the session ended: wait for the next sign-in
let epoch = 0;                         // a write scheduled before a wipe must not land after it
let timer: ReturnType<typeof setTimeout> | undefined;
let chain: Promise<void> = Promise.resolve();
let warned = false;
let channel: BroadcastChannel | null = null;

// The waiting queue (queue.ts) follows who is signed in: it is told each time that changes.
const accountListeners = new Set<() => void>();
function announce() { accountListeners.forEach((fn) => { try { fn(); } catch { /* one listener must not stop the others */ } }); }
export function onAccountChange(fn: () => void): () => void { accountListeners.add(fn); return () => { accountListeners.delete(fn); }; }

/** The account that is signed in on this tab right now (null when signed out, the session ended or another tab changed it). */
export function activeAccount(): string | null { return !suspended && !ended ? current : null; }

const rowKey = (userId: string) => `${userId}:reads`;

/** Is this saved row still within 7 days of the last time the server confirmed its account? */
async function isFresh(userId: string, row?: Saved | null): Promise<boolean> {
  if (!row || typeof row.savedAt !== "number") return false;
  const known = await store.get<Confirmed>("meta", "confirmed");
  let at = known?.userId === userId && typeof known.at === "number" ? known.at : null;
  if (at === null) {   // a copy made before this was recorded: its date is fixed now, so later offline saves do not move it
    at = row.savedAt;
    await store.put("meta", "confirmed", { userId, at } satisfies Confirmed);
  }
  return Date.now() - at < RETAIN_MS;
}

async function forgetSaved(userId: string): Promise<void> {
  await store.del("saved", rowKey(userId));
  await store.del("meta", "lastAccount");
  await store.del("meta", "confirmed");
}

/** The server itself has just answered that this account is signed in: the 7 days start again. Never throws. */
export function accountConfirmed(userId: string): Promise<void> {
  return enqueue(() => store.put("meta", "confirmed", { userId, at: Date.now() } satisfies Confirmed));
}

function meIdOf(state?: DehydratedState): string | undefined {
  const data = state?.queries?.find((q) => q.queryKey[0] === "me")?.state.data as { id?: unknown } | null | undefined;
  return typeof data?.id === "string" ? data.id : undefined;
}

function unavailable(e?: unknown) {
  if (warned) return;
  warned = true;
  const err = e as { name?: string; message?: string } | undefined;
  const full = err?.name === "QuotaExceededError" || !!err?.message?.includes("storage may be full");
  notify({ tone: "info", key: "offline-saving",
    title: full ? "This phone's storage is full" : "Offline saving is not available in this browser",
    description: full ? "Nothing new can be kept for use without signal. Free some space on the phone." : "The app works as usual while you have a signal.",
    duration: 10000 });
}

function enqueue(task: () => Promise<void>): Promise<void> {
  chain = chain.catch(() => undefined).then(task).catch(() => undefined);
  return chain;
}

function withLimit<T>(p: Promise<T>, fallback: T): Promise<T> {
  return new Promise((resolve) => {
    const t = setTimeout(() => resolve(fallback), GIVE_UP_MS);
    p.then((v) => { clearTimeout(t); resolve(v); }, () => { clearTimeout(t); resolve(fallback); });
  });
}

function tell(message: TabMessage) {
  try { channel?.postMessage(message); } catch { /* other tabs will notice at their next check */ }
}

function snapshot(qc: QueryClient): DehydratedState {
  // Anything that holds data is saved, also when the latest refresh failed (offline): the data is still the last good copy.
  const state = dehydrate(qc, {
    shouldDehydrateQuery: (q) => q.state.data != null && SAVED_KEYS.has(String(q.queryKey[0])),
  });
  const market = state.queries.filter((q) => String(q.queryKey[0]).startsWith("market-"))
    .sort((a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt).slice(MAX_MARKET_QUERIES);
  return {
    ...state,
    queries: state.queries.filter((q) => !market.includes(q)).map((q) => ({
      ...q,
      // never store an error object: the copy is "data, last updated at ..."
      state: { ...q.state, status: "success" as const, error: null, errorUpdateCount: 0, errorUpdatedAt: 0, fetchFailureCount: 0, fetchFailureReason: null },
    })),
  };
}

function schedule() {
  if (timer) clearTimeout(timer);
  timer = setTimeout(save, SAVE_DELAY_MS);
}

function save() {
  timer = undefined;
  if (suspended || !client || !current) return;
  const user = current, mine = epoch;
  let state: DehydratedState;
  try { state = snapshot(client); } catch { return; }
  if (meIdOf(state) !== user) return;   // the copy of /auth/me must be this account's
  void enqueue(async () => {
    if (mine !== epoch || suspended) return;
    try {
      // another tab may have signed somebody else in since: then this tab must not write
      if ((await store.get<string>("meta", "lastAccount")) !== user) return;
      await store.put("saved", rowKey(user), { v: 1, savedAt: Date.now(), state } satisfies Saved);
    } catch (e) {
      unavailable(e);   // blocked or full: keep working without saving
    }
  });
}

function purgeMemory() {
  try { client?.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" }); } catch { /* nothing to do */ }
  hydratedFor = null;
}

/** Another tab signed out or signed somebody else in: this tab stops saving, drops what it holds and stops showing that
 *  person. It must work without signal too, so nothing here waits for the server. */
function otherTabChanged(msg: TabMessage) {
  if (msg.type === "signed-in" && (!current || msg.userId === current)) return;
  const mine = current;
  stopSaving();
  ended = true;       // the other tab already did the clearing: a 401 here must not start it again
  current = null;
  purgeMemory();
  const qc = client;
  if (msg.type === "signed-in") { window.location.reload(); return; }   // somebody else: start again as that account
  if (!qc) return;
  // "signed out" about another account than this tab's (a tab left behind noticed the change): ask who is signed in
  if (msg.userId && mine && msg.userId !== mine) { void qc.invalidateQueries({ queryKey: ["me"] }); return; }
  // signed out: the screens that need an account go to the sign-in page at once
  void qc.cancelQueries({ queryKey: ["me"] }).then(() => { qc.setQueryData(["me"], null); });
}

/** The server itself said this may not be seen any more (access removed) or is no longer there. A lost connection, a server
 *  error, "too many requests" and a proxy's own page (no error code of ours) are not this. */
function refused(error: unknown): boolean {
  const e = error as { status?: number; code?: string } | null | undefined;
  return (e?.status === 403 || e?.status === 404) && !!e.code && e.code !== "error" && e.code !== "http_error";
}

/** Call once from main.tsx. */
export function startOfflineSaving(qc: QueryClient): void {
  client = qc;
  qc.getQueryCache().subscribe((ev) => {
    const key = String(ev.query?.queryKey?.[0]);
    // Refused on asking again: the old copy goes, from the screen (which then shows the error) and from the phone.
    if (key !== "me" && (SAVED_KEYS.has(key) || key === "case") && ev.query.state.data !== undefined && refused(ev.query.state.error)) {
      ev.query.setState({ data: undefined, dataUpdatedAt: 0 });
      if (!suspended && current) { if (timer) clearTimeout(timer); save(); }   // written at once, not after the usual delay
      return;
    }
    if (!suspended && current && SAVED_KEYS.has(key)) schedule();
  });
  // leaving the page: write what is waiting for the delay
  const flush = () => { if (timer) { clearTimeout(timer); save(); } };
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flush(); });
  window.addEventListener("pagehide", flush);
  try {
    if (typeof BroadcastChannel !== "undefined") {
      channel = new BroadcastChannel("agrimind-offline");
      channel.onmessage = (e) => { if (e.data?.type === "signed-in" || e.data?.type === "signed-out") otherTabChanged(e.data); };
    }
  } catch { channel = null; }
  // the connection is back: ask the server again (a real 401 then signs the person out as usual)
  onBackOnline(() => { void qc.invalidateQueries(); });
  // saved reads nobody has opened for 7 days are dropped, with the "last account" note
  void enqueue(async () => {
    const last = await store.get<string>("meta", "lastAccount");
    if (!last) return;
    if (!(await isFresh(last, await store.get<Saved>("saved", rowKey(last))))) await forgetSaved(last);
  });
}

/** The server (`confirmed`) or the saved copy (offline) says who is signed in. Puts back that account's saved data. Never throws. */
export async function accountSignedIn(me: { id: string }, confirmed = false): Promise<void> {
  const qc = client;
  if (!qc) return;
  const before = current;
  // on the same serial chain as the start-up clean-up and the wipes, so none of them runs in the middle of another
  await withLimit(enqueue(async () => {
    try {
      if (current && current !== me.id) purgeMemory();   // another account in this tab: nothing of the last one stays in memory
      const last = await store.get<string>("meta", "lastAccount");
      // every saved or waiting row that is not this account's goes: no orphans of earlier accounts
      await store.purgeRows((_s, key) => !key.startsWith(`${me.id}:`));
      const kept = await store.get<{ userId: string; until: number }>("meta", "keptQueue");
      if (kept) {
        // after an expired session the waiting entries stay for 7 days, for the same account only
        if (kept.userId === me.id && kept.until < Date.now()) await store.clearAccount(me.id, ["saved"]);
        await store.del("meta", "keptQueue");
      }
      if (last !== me.id) await store.put("meta", "lastAccount", me.id);
      if (hydratedFor !== me.id) {
        const row = await store.get<Saved>("saved", rowKey(me.id));
        if (row) {
          if ((await isFresh(me.id, row)) && row.v === 1 && meIdOf(row.state) === me.id) {
            const queries = row.state.queries.filter((q) => q.queryKey[0] !== "me" && SAVED_KEYS.has(String(q.queryKey[0])));
            hydrate(qc, { ...row.state, queries });   // keeps anything newer that is already in memory
          } else {
            await store.del("saved", rowKey(me.id));   // old, or not this account's after all
          }
        }
      }
      // after the old date was judged above
      if (confirmed) await store.put("meta", "confirmed", { userId: me.id, at: Date.now() } satisfies Confirmed);
    } catch (e) {
      unavailable(e);
    }
  }), undefined);
  hydratedFor = me.id;
  current = me.id;
  ended = false;
  suspended = false;
  if (before !== me.id) tell({ type: "signed-in", userId: me.id });
  schedule();
  announce();
}

/** Offline: the copy of /auth/me saved for the last signed-in account (not older than 7 days), or null. Never throws. */
export async function cachedMe<T extends { id: string }>(): Promise<T | null> {
  return withLimit((async () => {
    try {
      const last = await store.get<string>("meta", "lastAccount");
      if (!last) return null;
      const row = await store.get<Saved>("saved", rowKey(last));
      if (!row || !(await isFresh(last, row))) {
        await forgetSaved(last);
        return null;
      }
      const me = row.state?.queries?.find((q) => q.queryKey[0] === "me")?.state.data as T | undefined;
      return me && typeof me.id === "string" && me.id === last ? me : null;
    } catch (e) {
      unavailable(e);
      return null;
    }
  })(), null);
}

function stopSaving() {
  suspended = true;
  epoch++;
  if (timer) clearTimeout(timer);
  timer = undefined;
  announce();
}

/** The server said the session is gone (401, refresh refused). Saved reads of everybody are removed at once; the waiting entries
 *  of this account are kept 7 days for the same account. */
export function sessionEnded(): void {
  if (ended) return;
  ended = true;
  stopSaving();
  const user = current;
  tell({ type: "signed-out", userId: user });
  void enqueue(async () => {
    const marker = await store.get<{ userId: string; until: number }>("meta", "keptQueue");
    const last = await store.get<string>("meta", "lastAccount");
    const id = user ?? last ?? marker?.userId ?? null;
    await store.purgeRows((s, key) => !(s === "queue" && id && key.startsWith(`${id}:`)));
    await store.del("meta", "lastAccount");
    await store.del("meta", "confirmed");
    if (id && marker?.userId !== id) await store.put("meta", "keptQueue", { userId: id, until: Date.now() + KEEP_QUEUE_MS });
  });
}

/** The person signed out, signed out everywhere or deleted the account: everything saved goes, queue included. */
export async function clearSavedData(): Promise<void> {
  const user = current;
  ended = true;
  stopSaving();
  current = null;
  hydratedFor = null;
  tell({ type: "signed-out", userId: user });
  await withLimit(enqueue(async () => {
    await store.purgeRows(() => true);
    await store.del("meta", "lastAccount");
    await store.del("meta", "keptQueue");
    await store.del("meta", "confirmed");
  }), undefined);
}

// ---------------- a sign-out that could not reach the server ----------------
// The cookie is still valid then. The fact is kept in IndexedDB (and localStorage, which can be read at once) and the
// logout is repeated as soon as there is a signal, before anything else is asked of the server (see lib/auth.tsx).

export async function markSignOutPending(): Promise<void> {
  try { localStorage.setItem(SIGNOUT_FLAG, "1"); } catch { /* blocked */ }
  await withLimit(store.put("meta", "signOutPending", Date.now()).catch(() => undefined), undefined);
}

export function signOutPendingFast(): boolean {
  try { return localStorage.getItem(SIGNOUT_FLAG) === "1"; } catch { return false; }
}

export async function isSignOutPending(): Promise<boolean> {
  if (signOutPendingFast()) return true;
  return withLimit(store.get("meta", "signOutPending").then((v) => !!v, () => false), false);
}

export async function clearSignOutPending(): Promise<void> {
  try { localStorage.removeItem(SIGNOUT_FLAG); } catch { /* blocked */ }
  await withLimit(store.del("meta", "signOutPending").catch(() => undefined), undefined);
  window.dispatchEvent(new Event("am-signout-pending"));
}
