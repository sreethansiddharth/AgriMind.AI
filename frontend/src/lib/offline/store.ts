// A small IndexedDB wrapper for everything saved on the phone for offline use. No library.
// One database, three object stores:
//   saved  the read data (what the person last saw), one row per account:  key "<userId>:reads"
//   queue  entries waiting to be sent (Task 4 fills it), keys start with "<userId>:"
//   meta   small facts that are not about one account: "lastAccount", "keptQueue"
// Every row of an account starts with "<userId>:", so clearAccount() can remove one account's rows from every store,
// and another account never reads them. Every call rejects when IndexedDB is missing, blocked or full: callers catch.

const DB_NAME = "agrimind_offline";
const STORES = ["saved", "queue", "meta"] as const;
export type StoreName = (typeof STORES)[number];

let opening: Promise<IDBDatabase> | null = null;

function open(): Promise<IDBDatabase> {
  if (opening) return opening;
  const attempt = new Promise<IDBDatabase>((resolve, reject) => {
    try {
      if (typeof indexedDB === "undefined" || !indexedDB) throw new Error("IndexedDB is not available");
      const req = indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = () => {
        for (const s of STORES) if (!req.result.objectStoreNames.contains(s)) req.result.createObjectStore(s);
      };
      req.onsuccess = () => {
        const db = req.result;
        db.onversionchange = () => { db.close(); opening = null; };
        db.onclose = () => { opening = null; };
        resolve(db);
      };
      req.onerror = () => reject(req.error ?? new Error("IndexedDB could not be opened"));
      req.onblocked = () => reject(new Error("IndexedDB is blocked"));
    } catch (e) {
      reject(e);
    }
  });
  opening = attempt;
  attempt.catch(() => { if (opening === attempt) opening = null; });  // try again next time
  return attempt;
}

async function run<T>(names: StoreName[], mode: IDBTransactionMode, work: (t: IDBTransaction) => IDBRequest<T> | void): Promise<T | undefined> {
  const db = await open();
  return new Promise<T | undefined>((resolve, reject) => {
    let t: IDBTransaction;
    try {
      t = db.transaction(names, mode);
    } catch (e) {
      reject(e);
      return;
    }
    let req: IDBRequest<T> | void;
    try { req = work(t); } catch (e) { reject(e); try { t.abort(); } catch { /* already over */ } return; }
    t.oncomplete = () => resolve(req ? req.result : undefined);
    t.onerror = () => reject(t.error ?? new Error("IndexedDB error"));
    t.onabort = () => reject(t.error ?? new Error("IndexedDB write was stopped (storage may be full)"));
  });
}

export const get = <T = unknown>(store: StoreName, key: string) =>
  run<T>([store], "readonly", (t) => t.objectStore(store).get(key));

export const put = (store: StoreName, key: string, value: unknown) =>
  run([store], "readwrite", (t) => t.objectStore(store).put(value, key)).then(() => undefined);

export const del = (store: StoreName, key: string) =>
  run([store], "readwrite", (t) => t.objectStore(store).delete(key)).then(() => undefined);

export { del as delete };

/** Removes every row of one account from every store except `meta`, and from `keep` too if given (the queue after a forced sign-out). */
export function clearAccount(userId: string, keep: StoreName[] = []): Promise<void> {
  const range = IDBKeyRange.bound(`${userId}:`, `${userId}:￿`);
  const names = STORES.filter((s) => s !== "meta" && !keep.includes(s));
  return run(names, "readwrite", (t) => { names.forEach((s) => t.objectStore(s).delete(range)); }).then(() => undefined);
}

/** Deletes the rows of the `saved` and `queue` stores for which `doomed` says yes (any account). */
export function purgeRows(doomed: (store: StoreName, key: string) => boolean): Promise<void> {
  const names: StoreName[] = ["saved", "queue"];
  return run(names, "readwrite", (t) => {
    for (const s of names) {
      const req = t.objectStore(s).openCursor();
      req.onsuccess = () => {
        const c = req.result;
        if (!c) return;
        if (doomed(s, String(c.key))) c.delete();
        c.continue();
      };
    }
  }).then(() => undefined);
}

/** Every value of one store whose key starts with `prefix` (one account's rows). */
export function list<T = unknown>(store: StoreName, prefix: string): Promise<{ key: string; value: T }[]> {
  const out: { key: string; value: T }[] = [];
  return run([store], "readonly", (t) => {
    const req = t.objectStore(store).openCursor(IDBKeyRange.bound(prefix, `${prefix}￿`));
    req.onsuccess = () => {
      const c = req.result;
      if (!c) return;
      out.push({ key: String(c.key), value: c.value as T });
      c.continue();
    };
  }).then(() => out);
}

export const SKIP = Symbol("skip");

/** Reads a row and writes back what `change` returns, in ONE transaction (nobody can write in between). A row that does not
 *  exist is not created unless `create` is true: a late update must never bring back a row that was discarded or wiped.
 *  Returns true when something was written. */
export function modify<T>(store: StoreName, key: string, change: (old: T | undefined) => T | typeof SKIP, create = false): Promise<boolean> {
  let wrote = false;
  return run([store], "readwrite", (t) => {
    const os = t.objectStore(store);
    const req = os.get(key);
    req.onsuccess = () => {
      const old = req.result as T | undefined;
      if (old === undefined && !create) return;
      const next = change(old);
      if (next === SKIP) return;
      os.put(next, key);
      wrote = true;
    };
  }).then(() => wrote);
}
