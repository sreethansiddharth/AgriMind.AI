// Translates the text that is on screen, including text that appears later, without changing React's elements.
// Only text values are rewritten (never nodes added or removed), and the English original is kept so it can be restored.
// Numbers are swapped for {0}, {1}... before sending, so the same sentence is translated once and no figure can change.
// Never sent: anything inside translate="no", the user's own names (see protect), emails and phone numbers.

import { api } from "./api";
import { isOnline } from "./offline/status";

const ATTRS = ["placeholder", "title", "aria-label", "alt"];
const SKIP = '[translate="no"], .notranslate, script, style, textarea, code, pre, noscript';
const PERSONAL = /[\w.+-]+@[\w-]+\.\w+|(?:\+?\d[\s-]?){8,}/;
const NUMBER = /\d+(?:[.,]\d+)*/g;
const BATCH = 50;
const MAX_CHARS = 700;
const STORE_LIMIT = 4000;

type Kept = { orig: string; written: string };

let protectedWords: string[] = [];
/** Names that belong to the user (their own name, farm names): they stay as written and are not sent anywhere. */
export function protect(words: (string | null | undefined)[]) {
  protectedWords = [...new Set(words.filter((w): w is string => !!w && w.trim().length > 1).map((w) => w.trim()))].sort((a, b) => b.length - a.length);
}

/** Swaps numbers and protected names for placeholders. Returns what to translate and how to put the values back. */
function mask(text: string): { key: string; values: string[] } {
  const values: string[] = [];
  const parts = protectedWords.length
    ? new RegExp(`(${protectedWords.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")}|\\d+(?:[.,]\\d+)*)`, "g")
    : NUMBER;
  const key = text.replace(parts, (m) => `{${values.push(m) - 1}}`);
  return { key, values };
}

const unmask = (t: string, values: string[]) => t.replace(/\{(\d+)\}/g, (m, i) => values[Number(i)] ?? m);

/** English text worth sending: mostly Latin letters, outside the placeholders. */
function wanted(key: string): boolean {
  if (key.length > MAX_CHARS || PERSONAL.test(key)) return false;
  const bare = key.replace(/\{\d+\}/g, "");
  const latin = (bare.match(/[A-Za-z]/g) ?? []).length;
  const letters = (bare.match(/\p{L}/gu) ?? []).length;
  return latin >= 2 && latin * 2 >= letters;
}

export function startTranslating(lang: string, onState: (s: { busy: boolean; missing: boolean }) => void): () => void {
  const storeKey = `am_tr_${lang}`;
  let cache: Record<string, string> = {};
  try { cache = JSON.parse(localStorage.getItem(storeKey) || "{}"); } catch { /* unreadable: start empty */ }

  const texts = new WeakMap<Text, Kept>();
  const attrs = new WeakMap<Element, Record<string, Kept>>();
  const queue = new Set<string>();
  const later = new Set<string>();  // dropdown entries: translated after the text that is actually in view
  const failed = new Map<string, number>();
  let stopped = false, sending = false, scanTimer = 0, sendTimer = 0;

  function kept(prev: Kept | undefined, current: string): Kept {
    // A value that is not what we wrote was set by the app: it is the new English original.
    return prev && prev.written === current ? prev : { orig: current, written: current };
  }

  /** The translation of an English string if known; otherwise queues it and returns the English. */
  function lookup(english: string, hidden = false): string {
    const lead = english.match(/^\s*/)![0], trail = english.match(/\s*$/)![0];
    const core = english.trim().replace(/\s+/g, " ");
    if (!core) return english;
    const { key, values } = mask(core);
    if (!wanted(key)) return english;
    if (cache[key] !== undefined) return lead + unmask(cache[key], values) + trail;
    if ((failed.get(key) ?? 0) < 3) (hidden ? later : queue).add(key);
    return english;
  }

  /** Text nodes that belong to one sentence (React splits "Needs {x} mm" into three nodes) are translated together. */
  function doGroup(nodes: Text[]) {
    const states = nodes.map((n) => kept(texts.get(n), n.nodeValue ?? ""));
    const english = states.map((s) => s.orig).join("");
    const out = lookup(english, nodes[0].parentElement?.tagName === "OPTION");
    nodes.forEach((n, i) => {
      const next = out === english ? states[i].orig : i === 0 ? out : "";
      states[i].written = next;
      texts.set(n, states[i]);
      if (n.nodeValue !== next) n.nodeValue = next;
    });
  }

  function doElement(el: Element) {
    if (el.matches(SKIP)) return;
    // An <option> without a value would submit its text: pin the English as the value before translating.
    if (el instanceof HTMLOptionElement && !el.hasAttribute("value")) el.setAttribute("value", el.text);
    for (const name of ATTRS) {
      const current = el.getAttribute(name);
      if (!current) continue;
      const store = attrs.get(el) ?? {};
      const state = kept(store[name], current);
      state.written = lookup(state.orig);
      store[name] = state;
      attrs.set(el, store);
      if (current !== state.written) el.setAttribute(name, state.written);
    }
    const children = Array.from(el.childNodes);
    const own = children.filter((c): c is Text => c.nodeType === Node.TEXT_NODE);
    if (own.length && own.length === children.length) doGroup(own);
    else own.forEach((n) => doGroup([n]));
    for (const c of Array.from(el.children)) doElement(c);
  }

  function scan() {
    scanTimer = 0;
    if (stopped) return;
    doElement(document.body);
    if ((queue.size || later.size) && !sending && !sendTimer) sendTimer = window.setTimeout(send, 150);
  }
  const rescan = () => { if (!scanTimer && !stopped) scanTimer = window.setTimeout(scan, 60); };

  async function send() {
    sendTimer = 0;
    if (stopped || sending) return;
    // Translation needs the internet: offline, wait (without using up the three tries) and show the English text.
    if (!isOnline()) { sendTimer = window.setTimeout(send, 5000); return; }
    const batch = [...new Set([...queue, ...later])].slice(0, BATCH);
    if (!batch.length) return;
    sending = true;
    onState({ busy: true, missing: false });
    let wait = 150;
    try {
      const r = await api<{ translations: (string | null)[]; pending: boolean }>("/i18n/translate", { body: { lang, texts: batch }, toast: false });
      let got = 0;
      batch.forEach((key, i) => {
        queue.delete(key);
        later.delete(key);
        const t = r.translations[i];
        if (t) { cache[key] = t; got++; } else failed.set(key, (failed.get(key) ?? 0) + 1);
      });
      if (!got && r.pending) wait = 20_000;  // quota or outage: do not hammer the server
      if (got) {
        const entries = Object.entries(cache);
        try { localStorage.setItem(storeKey, JSON.stringify(Object.fromEntries(entries.slice(-STORE_LIMIT)))); } catch { /* full: keep in memory */ }
      }
    } catch {
      batch.forEach((key) => { queue.delete(key); later.delete(key); failed.set(key, (failed.get(key) ?? 0) + 1); });
      wait = 20_000;
    } finally {
      sending = false;
    }
    if (stopped) return;
    doElement(document.body);
    if (queue.size || later.size) sendTimer = window.setTimeout(send, wait);
    else if (failed.size) {
      onState({ busy: false, missing: true });
      sendTimer = window.setTimeout(() => { sendTimer = 0; scan(); }, 30_000);  // failed texts are tried up to three times
    } else onState({ busy: false, missing: false });
  }

  const observer = new MutationObserver(rescan);
  observer.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  scan();

  return () => {
    stopped = true;
    observer.disconnect();
    clearTimeout(scanTimer);
    clearTimeout(sendTimer);
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let n: Node | null = walker.currentNode; n; n = walker.nextNode()) {
      if (n instanceof Text) {
        const s = texts.get(n);
        if (s && n.nodeValue === s.written) n.nodeValue = s.orig;
      } else if (n instanceof Element) {
        for (const [name, s] of Object.entries(attrs.get(n) ?? {})) if (n.getAttribute(name) === s.written) n.setAttribute(name, s.orig);
      }
    }
  };
}
