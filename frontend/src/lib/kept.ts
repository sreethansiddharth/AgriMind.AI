// useState that survives switching to another feature, and refreshing the page.
// Values live in sessionStorage (this tab only, gone when it is closed). Photos are too big for that, so they go to IndexedDB,
// where anything older than a day is thrown away. Signing out clears both. A request that finishes after you have left a page
// still saves its answer here.
import { type Dispatch, type SetStateAction, useEffect, useState, useSyncExternalStore } from "react";
import { useMe } from "./auth";
import { clearSavedData } from "./offline/persist";

const PREFIX = "am_kept:";
const DB = "am_kept";
const DAY = 24 * 60 * 60 * 1000;
const store = new Map<string, unknown>();
const listeners = new Set<() => void>();
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
const emit = () => listeners.forEach((l) => l());

const session = {
  get(key: string): string | null { try { return sessionStorage.getItem(key); } catch { return null; } },
  set(key: string, value: string) { try { sessionStorage.setItem(key, value); } catch { /* full or blocked: memory still works */ } },
  remove(match: (key: string) => boolean) {
    try { Object.keys(sessionStorage).filter(match).forEach((k) => sessionStorage.removeItem(k)); } catch { /* blocked */ }
  },
};

type Options = { temporary?: boolean };  // temporary: "a request is running" and the like, which a refresh must not bring back

export function useKept<T>(name: string, initial: T | (() => T), options: Options = {}): [T, Dispatch<SetStateAction<T>>] {
  const { data: me } = useMe();
  const key = `${me?.id ?? ""}:${name}`;  // another account on the same tab never sees it
  const [start] = useState(initial);
  const read = (): T => {
    if (!store.has(key) && !options.temporary) {
      const saved = session.get(PREFIX + key);
      if (saved !== null) {
        try { store.set(key, JSON.parse(saved)); } catch { /* unreadable: start fresh */ }
      }
    }
    return store.has(key) ? (store.get(key) as T) : start;
  };
  const value = useSyncExternalStore(subscribe, read);
  const set: Dispatch<SetStateAction<T>> = (next) => {
    const v = typeof next === "function" ? (next as (v: T) => T)(read()) : next;
    store.set(key, v);
    if (!options.temporary) session.set(PREFIX + key, JSON.stringify(v));
    emit();
  };
  return [value, set];
}

// ---------------- photos ----------------

type Saved = { files: File[]; at: number };

/** Identifies this tab across refreshes, so two tabs do not share one draft. */
function tabId(): string {
  let id = session.get(PREFIX + "tab");
  if (!id) session.set(PREFIX + "tab", (id = `${Date.now()}-${Math.random().toString(36).slice(2)}`));
  return id;
}

function photos<T>(mode: IDBTransactionMode, work: (s: IDBObjectStore) => IDBRequest<T>): Promise<T | undefined> {
  return new Promise((resolve) => {
    try {
      const open = indexedDB.open(DB, 1);
      open.onupgradeneeded = () => open.result.createObjectStore("files");
      open.onerror = () => resolve(undefined);
      open.onsuccess = () => {
        const tx = open.result.transaction("files", mode);
        const request = work(tx.objectStore("files"));
        tx.oncomplete = () => { open.result.close(); resolve(request.result); };
        tx.onerror = tx.onabort = () => { open.result.close(); resolve(undefined); };
      };
    } catch {
      resolve(undefined);  // no IndexedDB (some private modes): photos then survive switching pages only
    }
  });
}

// Photos left by tabs that were closed are removed the next time the app is opened a day or more later.
void photos("readwrite", (s) => {
  const request = s.openCursor();
  request.onsuccess = () => {
    const c = request.result;
    if (!c) return;
    if (Date.now() - (c.value as Saved).at > DAY) c.delete();
    c.continue();
  };
  return request;
});

const NO_FILES: File[] = [];

export function useKeptFiles(name: string): [File[], (files: File[]) => void] {
  const { data: me } = useMe();
  const key = `${me?.id ?? ""}:${name}`;
  const [files, setFiles] = useKept<File[]>(name, NO_FILES, { temporary: true });
  useEffect(() => {
    if (store.has(key)) return;
    void photos<Saved>("readonly", (s) => s.get(`${tabId()}:${key}`)).then((saved) => {
      if (saved && !store.has(key)) { store.set(key, saved.files); emit(); }  // never replaces photos added meanwhile
    });
  }, [key]);
  const set = (next: File[]) => {
    setFiles(next);
    const id = `${tabId()}:${key}`;
    void photos("readwrite", (s) => (next.length ? s.put({ files: next, at: Date.now() } satisfies Saved, id) : s.delete(id)) as IDBRequest);
  };
  return [files, set];
}

// ---------------- clearing ----------------

/** Drops one form's values (names starting with `prefix`), for example after it is saved or cancelled. */
export function forget(prefix: string) {
  const mine = (key: string) => key.slice(key.indexOf(":") + 1).startsWith(prefix);
  [...store.keys()].filter(mine).forEach((k) => store.delete(k));
  session.remove((k) => k.startsWith(PREFIX) && mine(k.slice(PREFIX.length)));
  emit();
}

/** Everything, on signing out. */
export async function forgetAll(): Promise<void> {
  store.clear();
  session.remove((k) => k.startsWith(PREFIX));
  await photos("readwrite", (s) => s.clear());
  await clearSavedData();  // the saved information and waiting entries of this account (lib/offline)
}
