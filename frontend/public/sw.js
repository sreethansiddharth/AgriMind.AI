// AgriMind service worker: shows push notifications and opens the app when one is tapped.
// Plain classic script (no imports, no build step). It also keeps the app files so the app opens without signal
// (see the app shell section at the end). Nothing under /api/ is ever cached here.

self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("push", (event) => {
  let payload = { title: "AgriMind", body: "Open AgriMind to read it." };
  try {
    const data = event.data ? event.data.json() : null;
    if (data && typeof data === "object") payload = data;
  } catch (e) {
    // keep the generic message
  }
  const title = String(payload.title || "AgriMind").slice(0, 100);
  const body = String(payload.body || "Open AgriMind to read it.").slice(0, 300);
  const options = {
    body: body,
    icon: "/icon.svg",
    badge: "/icon.svg",
    data: { url: typeof payload.url === "string" ? payload.url : "/dashboard" },
  };
  if (typeof payload.tag === "string" && payload.tag) options.tag = payload.tag.slice(0, 100);
  event.waitUntil(self.registration.showNotification(title, options));
});

function targetUrl(raw) {
  const fallback = new URL("/dashboard", self.location.origin).href;
  if (typeof raw !== "string" || raw.charAt(0) !== "/" || raw.indexOf("//") === 0) return fallback;
  try {
    const u = new URL(raw, self.location.origin);
    return u.origin === self.location.origin ? u.href : fallback;
  } catch (e) {
    return fallback;
  }
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = targetUrl(event.notification.data && event.notification.data.url);
  event.waitUntil(
    (async () => {
      const list = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      for (const client of list) {
        if (new URL(client.url).origin !== self.location.origin) continue;
        try {
          await client.focus();
          if ("navigate" in client) await client.navigate(target);
          return;
        } catch (e) {
          // try the next window, then open a new one
        }
      }
      await self.clients.openWindow(target);
    })(),
  );
});

// ---- App shell (offline start) ----
// Bump APP_SHELL_VERSION whenever this file's caching rules change: a new version has a new cache name and
// activate deletes every older AgriMind cache.
// Rules:
//  * The shell (cached "/index.html" and "/") is stored only when EVERY /assets/ file it references is already
//    cached, so an offline start never finds a page whose scripts are missing. If anything fails, the previously
//    stored shell (and its files) stay as they were.
//  * The set of /assets/ files the stored shell references is remembered in the cache (SET_KEY). When a new
//    index.html references a different set (a new deploy), cached /assets/ entries that the new index.html does
//    not reference are deleted (lazy chunks are fetched again when used online). Old hashed files therefore
//    live only until the next deploy's shell is stored.
//  * index.html is always network first (3 s), so a new build is used on the next online load.
//  * Only 200 responses that are not HTML are cached for /assets/ (.js only with a JavaScript type, .css only as text/css); the shell must be a non-redirected 200 HTML
//    page containing id="root" and at least one /assets/ reference (the Vite dev server's page has none, so it
//    is never cached). Nothing under /api/ (so nothing under /api/v1/auth) and nothing but GET is touched.
const APP_SHELL_VERSION = "4";
const CACHE_PREFIX = "agrimind-shell-";
const CACHE_NAME = CACHE_PREFIX + APP_SHELL_VERSION;
const NAVIGATION_TIMEOUT_MS = 3000;
const INDEX_KEY = "/index.html";
const ROOT_KEY = "/";
const ICON_KEY = "/icon.svg";
const SET_KEY = "/__shell-assets.json";
const MATCH = { ignoreVary: true }; // the page's request (Origin header) differs from ours; Vite sends Vary: Origin

function isApiPath(path) {
  return path === "/api" || path.indexOf("/api/") === 0;
}

function contentType(res) {
  return (res.headers.get("content-type") || "").toLowerCase();
}

// A script or style sheet is kept only when the answer says it is one (a proxy or hotspot can answer 200 with anything).
function okAsset(res, path) {
  if (!res || res.status !== 200) return false;
  const type = contentType(res);
  if (/\.m?js$/.test(path)) return type.indexOf("javascript") !== -1;
  if (/\.css$/.test(path)) return type.indexOf("text/css") === 0;
  return type.indexOf("text/html") === -1;
}

function assetRefs(html) {
  const out = [];
  const re = /(?:src|href)\s*=\s*["'](\/assets\/[^"'#?\s]+)["']/g;
  let m;
  while ((m = re.exec(html))) if (out.indexOf(m[1]) === -1) out.push(m[1]);
  return out.sort();
}

function okShell(res, html) {
  return (
    !!res &&
    res.status === 200 &&
    !res.redirected &&
    contentType(res).indexOf("text/html") !== -1 &&
    html.indexOf('id="root"') !== -1 &&
    assetRefs(html).length > 0
  );
}

async function cacheAsset(cache, path) {
  if (await cache.match(path, MATCH)) return true;
  try {
    const res = await fetch(path);
    if (!okAsset(res, path)) return false;
    await cache.put(path, res);
    return true;
  } catch (e) {
    return false;
  }
}

// Stores the shell only when it is complete; returns true when stored (or already identical).
async function storeShell(cache, res, html) {
  if (!okShell(res, html)) return false;
  const refs = assetRefs(html);
  const results = await Promise.all(refs.map((r) => cacheAsset(cache, r)));
  if (results.indexOf(false) !== -1) return false; // incomplete: keep the old shell
  let previous = null;
  try {
    const stored = await cache.match(SET_KEY);
    previous = stored ? await stored.json() : null;
  } catch (e) {
    previous = null;
  }
  const headers = { "content-type": "text/html; charset=utf-8" };
  try {
    await cache.put(INDEX_KEY, new Response(html, { status: 200, headers }));
    await cache.put(ROOT_KEY, new Response(html, { status: 200, headers }));
    await cache.put(SET_KEY, new Response(JSON.stringify(refs), { headers: { "content-type": "application/json" } }));
  } catch (e) {
    return false; // a write failed (storage full): keep everything, prune nothing
  }
  // Prune only when a previous set is known and differs (a new deploy); an unknown set may hold files that a
  // priming message cached, so nothing is deleted then. The new shell is already written at this point.
  if (previous && previous.join("\n") !== refs.join("\n")) {
    try {
      for (const req of await cache.keys()) {
        const path = new URL(req.url).pathname;
        if (path.indexOf("/assets/") === 0 && refs.indexOf(path) === -1) await cache.delete(req);
      }
    } catch (e) {
      // pruning is best effort
    }
  }
  await dropOldCaches(cache);
  return true;
}

// True when this cache holds a shell and every file it references.
async function hasCompleteShell(cache) {
  try {
    const stored = await cache.match(SET_KEY);
    if (!stored || !(await cache.match(INDEX_KEY))) return false;
    const refs = await stored.json();
    for (const r of refs) if (!(await cache.match(r, MATCH))) return false;
    return refs.length > 0;
  } catch (e) {
    return false;
  }
}

// Older versions' caches are deleted only once this version's cache holds a complete shell.
async function dropOldCaches(cache) {
  try {
    if (!(await hasCompleteShell(cache))) return;
    const names = await caches.keys();
    await Promise.all(names.filter((n) => n.indexOf(CACHE_PREFIX) === 0 && n !== CACHE_NAME).map((n) => caches.delete(n)));
  } catch (e) {
    // ignore
  }
}

// Looks in this version's cache first, then in any older one that is still kept.
async function lookup(request) {
  try {
    const names = (await caches.keys()).filter((n) => n.indexOf(CACHE_PREFIX) === 0);
    names.sort((a, b) => (a === CACHE_NAME ? -1 : b === CACHE_NAME ? 1 : a < b ? 1 : -1));
    for (const n of names) {
      const hit = await (await caches.open(n)).match(request, MATCH);
      if (hit) return hit;
    }
  } catch (e) {
    // fall through
  }
  return null;
}

async function refreshShell(cache) {
  try {
    const res = await fetch(INDEX_KEY, { cache: "reload" });
    const html = res.status === 200 ? await res.text() : "";
    return await storeShell(cache, res, html);
  } catch (e) {
    return false;
  }
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      try {
        const cache = await caches.open(CACHE_NAME);
        await refreshShell(cache);
        try {
          const res = await fetch(ICON_KEY, { cache: "reload" });
          if (okAsset(res, ICON_KEY)) await cache.put(ICON_KEY, res);
        } catch (e) {
          // skip the icon
        }
      } catch (e) {
        // cache storage unavailable: the app still works online
      }
    })(),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      try {
        await dropOldCaches(await caches.open(CACHE_NAME));
      } catch (e) {
        // ignore
      }
    })(),
  );
});

async function cachedShell() {
  return (await lookup(INDEX_KEY)) || (await lookup(ROOT_KEY));
}

// track(promise) registers background work that must finish before the worker may stop.
async function navigationResponse(request, track) {
  const network = fetch(request);
  track(
    network
      .then(async (res) => {
        if (res.status !== 200) return;
        const copy = res.clone();
        const html = await copy.text();
        if (!okShell(res, html)) return;
        const cache = await caches.open(CACHE_NAME);
        await storeShell(cache, res, html);
      })
      .catch(() => {}),
  );
  let timer;
  const timeout = new Promise((resolve) => {
    timer = setTimeout(() => resolve(null), NAVIGATION_TIMEOUT_MS);
  });
  try {
    const first = await Promise.race([network, timeout]);
    if (first && (first.ok || first.type === "opaqueredirect")) return first; // redirects pass through
    const shell = await cachedShell();
    if (shell) return shell; // slow, failing (5xx) or non-ok answer: use the saved shell
    return first || network; // nothing saved: wait for the network or fail normally
  } catch (e) {
    const shell = await cachedShell();
    if (shell) return shell;
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

async function assetResponse(request, track) {
  let cache = null;
  try {
    cache = await caches.open(CACHE_NAME);
  } catch (e) {
    return fetch(request); // cache storage unavailable
  }
  const hit = (await cache.match(request, MATCH)) || (await lookup(request));
  if (hit) return hit;
  const res = await fetch(request);
  if (okAsset(res, new URL(request.url).pathname)) {
    const copy = res.clone();
    track(cache.put(request, copy).catch(() => {})); // storage full: the page still gets the file
  }
  return res;
}

// Keeps the worker alive until the background work started during a response has finished.
function respondTracked(event, make) {
  const pending = [];
  let release;
  event.waitUntil(new Promise((resolve) => (release = resolve)));
  const response = make((p) => pending.push(p));
  event.respondWith(response);
  response
    .catch(() => {})
    .then(() => Promise.all(pending))
    .catch(() => {})
    .then(() => release());
}

async function iconResponse(request, track) {
  let cache = null;
  try {
    cache = await caches.open(CACHE_NAME);
    const hit = await cache.match(ICON_KEY, MATCH);
    if (hit) return hit;
  } catch (e) {
    // cache storage unavailable: use the network
  }
  const res = await fetch(request);
  if (cache && okAsset(res, ICON_KEY)) track(cache.put(ICON_KEY, res.clone()).catch(() => {}));
  return res;
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  let url;
  try {
    url = new URL(request.url);
  } catch (e) {
    return;
  }
  if (url.origin !== self.location.origin) return;
  if (isApiPath(url.pathname)) return;
  if (url.pathname === ICON_KEY) {
    // the one non-hashed file the pages show: from the shell cache first, so the logo is there offline
    respondTracked(event, (track) => iconResponse(request, track));
  } else if (request.mode === "navigate") {
    respondTracked(event, (track) => navigationResponse(request, track));
  } else if (url.pathname.indexOf("/assets/") === 0 && !request.headers.has("range")) {
    respondTracked(event, (track) => assetResponse(request, track));
  }
});

// The page lists the files it has loaded so the very first visit also works offline.
self.addEventListener("message", (event) => {
  const data = event.data;
  if (!data || data.type !== "cache-urls" || !Array.isArray(data.urls)) return;
  if (!event.source || event.source.type !== "window") return;
  event.waitUntil(
    (async () => {
      try {
        const cache = await caches.open(CACHE_NAME);
        const assets = [];
        for (const raw of data.urls.slice(0, 200)) {
          if (typeof raw !== "string") continue;
          try {
            const u = new URL(raw, self.location.origin);
            if (u.origin === self.location.origin && u.pathname.indexOf("/assets/") === 0) assets.push(u.pathname);
          } catch (e) {
            // skip
          }
        }
        await Promise.all(assets.map((path) => cacheAsset(cache, path)));
        await refreshShell(cache);
        if (!(await cache.match(ICON_KEY, MATCH))) {
          try {
            const res = await fetch(ICON_KEY);
            if (okAsset(res, ICON_KEY)) await cache.put(ICON_KEY, res);
          } catch (e) {
            // skip
          }
        }
      } catch (e) {
        // ignore
      }
    })(),
  );
});

// ---- Waiting entries (Background Sync) ----
// The page asks for a sync called "agrimind-queue" when entries are waiting. When the signal returns the browser wakes this
// worker, which only tells the open AgriMind windows to send them (the page holds the saved entries and the sign-in).
// With no window open there is nothing to do: the app sends them the next time it starts.
self.addEventListener("sync", (event) => {
  if (event.tag !== "agrimind-queue") return;
  event.waitUntil(
    (async () => {
      try {
        const list = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
        for (const client of list) {
          try {
            if (new URL(client.url).origin === self.location.origin) client.postMessage({ type: "flush-queue" });
          } catch (e) {
            // skip this window
          }
        }
      } catch (e) {
        // nothing to tell
      }
    })(),
  );
});
