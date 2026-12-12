// Saves what the signed-in person has looked at, on this phone, per account, and puts it back at the next start.
//  - Only the successful results of the query keys in SAVED_KEYS are written (first element of the key). Nothing else:
//    no notifications, admin, shop, support, sessions, push devices or tickets.
//  - Rows are keyed "<userId>:reads"; "lastAccount" in the meta store says whose data may be shown at start. It is read back
//    only once we know who is signed in (online: the answer of /auth/me, offline: the saved copy of it).
//  - Signing out, "sign out everywhere", deleting the account, an expired session (401) or a different account signing in
//    all remove the previous account's rows.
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
const KEEP_QUEUE_MS = 7 * 24 * 60 * 60 * 1000;
const MAX_MARKET_QUERIES = 8;   // one per filter choice: keep the latest few only
const GIVE_UP_MS = 4000;        // a stuck database must never hold up sign-in or sign-out

type Saved = { v: 1; savedAt: number; state: DehydratedState };

let client: QueryClient | null = null;
let current: string | null = null;     // the account whose data is in memory and is being saved
let hydratedFor: string | null = null;
let suspended = true;                  // nothing is written until an account is known
let ended = false;                     // the session ended: wait for the next sign-in
let epoch = 0;                         // a write scheduled before a wipe must not land after it
let timer: ReturnType<typeof setTimeout> | undefined;
let chain: Promise<void> = Promise.resolve();
let warned = false;

const rowKey = (userId: string) => `${userId}:reads`;

function unavailable() {
  if (warned) return;
  warned = true;
  notify({ tone: "info", key: "offline-saving", title: "Offline saving is not available in this browser",
    description: "The app works as usual while you have a signal.", duration: 10000 });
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
  void enqueue(async () => {
    if (mine !== epoch || suspended) return;
    try {
      await store.put("saved", rowKey(user), { v: 1, savedAt: Date.now(), state } satisfies Saved);
    } catch {
      unavailable();   // blocked or full: keep working without saving
    }
  });
}

function purgeMemory() {
  try { client?.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" }); } catch { /* nothing to do */ }
  hydratedFor = null;
}

/** Call once from main.tsx. */
export function startOfflineSaving(qc: QueryClient): void {
  client = qc;
  qc.getQueryCache().subscribe((ev) => {
    if (suspended || !current) return;
    const key = ev.query?.queryKey?.[0];
    if (key !== undefined && SAVED_KEYS.has(String(key))) schedule();
  });
  // leaving the page: write what is waiting for the delay
  const flush = () => { if (timer) { clearTimeout(timer); save(); } };
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flush(); });
  window.addEventListener("pagehide", flush);
  // the connection is back: ask the server again (a real 401 then signs the person out as usual)
  onBackOnline(() => { void qc.invalidateQueries(); });
}

/** The server (or the saved copy, offline) says who is signed in. Puts back that account's saved data. Never throws. */
export async function accountSignedIn(me: { id: string }): Promise<void> {
  const qc = client;
  if (!qc) return;
  await withLimit((async () => {
    try {
      if (current && current !== me.id) purgeMemory();   // another account in this tab: nothing of the last one stays in memory
      const last = await store.get<string>("meta", "lastAccount");
      for (const other of new Set([last, current])) {
        if (other && other !== me.id) await store.clearAccount(other);   // a different account signs in: the previous one's data goes
      }
      const kept = await store.get<{ userId: string; until: number }>("meta", "keptQueue");
      if (kept) {
        // after an expired session the waiting entries stay for 7 days, for the same account only
        if (kept.userId !== me.id || kept.until < Date.now()) await store.clearAccount(kept.userId);
        await store.del("meta", "keptQueue");
      }
      if (last !== me.id) await store.put("meta", "lastAccount", me.id);
      if (hydratedFor !== me.id) {
        const row = await store.get<Saved>("saved", rowKey(me.id));
        if (row?.v === 1 && row.state?.queries) {
          const queries = row.state.queries.filter((q) => q.queryKey[0] !== "me" && SAVED_KEYS.has(String(q.queryKey[0])));
          hydrate(qc, { ...row.state, queries });   // keeps anything newer that is already in memory
        }
      }
    } catch {
      unavailable();
    }
  })(), undefined);
  hydratedFor = me.id;
  current = me.id;
  ended = false;
  suspended = false;
  schedule();
}

/** Offline: the copy of /auth/me saved for the last signed-in account, or null. Never throws. */
export async function cachedMe<T extends { id: string }>(): Promise<T | null> {
  return withLimit((async () => {
    try {
      const last = await store.get<string>("meta", "lastAccount");
      if (!last) return null;
      const row = await store.get<Saved>("saved", rowKey(last));
      const me = row?.state?.queries?.find((q) => q.queryKey[0] === "me")?.state.data as T | undefined;
      return me && me.id === last ? me : null;
    } catch {
      unavailable();
      return null;
    }
  })(), null);
}

function stopSaving() {
  suspended = true;
  epoch++;
  if (timer) clearTimeout(timer);
  timer = undefined;
}

/** The server said the session is gone (401). Saved reads are removed at once; waiting entries are kept 7 days for the same account. */
export function sessionEnded(): void {
  if (ended) return;
  ended = true;
  stopSaving();
  const user = current;
  void enqueue(async () => {
    const id = user ?? (await store.get<string>("meta", "lastAccount"));
    if (!id) return;
    await store.clearAccount(id, ["queue"]);
    await store.del("meta", "lastAccount");
    await store.put("meta", "keptQueue", { userId: id, until: Date.now() + KEEP_QUEUE_MS });
  });
}

/** The person signed out, signed out everywhere or deleted the account: everything saved for the account goes, queue included. */
export async function clearSavedData(): Promise<void> {
  ended = true;
  stopSaving();
  const user = current;
  current = null;
  hydratedFor = null;
  await withLimit(enqueue(async () => {
    const last = await store.get<string>("meta", "lastAccount");
    for (const id of new Set([user, last])) if (id) await store.clearAccount(id);
    await store.del("meta", "lastAccount");
    await store.del("meta", "keptQueue");
  }), undefined);
}
