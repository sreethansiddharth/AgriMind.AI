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
// Bump APP_SHELL_VERSION whenever this file's caching rules change. A new version has a new cache name and the
// activate step deletes every older AgriMind cache, so hashed files of older builds are kept only until the
// next activation. index.html is always fetched from the network first (3 s), so a new build is picked up on
// the next load and its new hashed files are fetched and cached then; an old index.html is used only offline.
const APP_SHELL_VERSION = "1";
const CACHE_PREFIX = "agrimind-shell-";
const CACHE_NAME = CACHE_PREFIX + APP_SHELL_VERSION;
const NAVIGATION_TIMEOUT_MS = 3000;
const SHELL_URLS = ["/", "/index.html", "/icon.svg"];

function isCacheable(res) {
  return !!res && (res.status === 200 || res.type === "opaque");
}

function isShellUrl(path) {
  return path.indexOf("/assets/") === 0 || SHELL_URLS.indexOf(path) !== -1;
}

// Never cache or touch the API, and never anything under the auth routes.
function isApiPath(path) {
  return path === "/api" || path.indexOf("/api/") === 0;
}

self.addEventListener("install", (event) => {
  // Cache what can be cached; one failing file must not stop the install.
  event.waitUntil(
    (async () => {
      try {
        const cache = await caches.open(CACHE_NAME);
        await Promise.all(
          SHELL_URLS.map(async (url) => {
            try {
              const res = await fetch(url, { cache: "reload" });
              if (isCacheable(res)) await cache.put(url, res);
            } catch (e) {
              // offline or missing: skip this file
            }
          }),
        );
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
        const names = await caches.keys();
        await Promise.all(
          names.filter((n) => n.indexOf(CACHE_PREFIX) === 0 && n !== CACHE_NAME).map((n) => caches.delete(n)),
        );
      } catch (e) {
        // ignore
      }
    })(),
  );
});

async function navigationResponse(request) {
  const cache = await caches.open(CACHE_NAME);
  const network = fetch(request).then(async (res) => {
    const type = res.headers.get("content-type") || "";
    if (res.status === 200 && type.indexOf("text/html") !== -1) {
      try {
        await cache.put("/index.html", res.clone());
      } catch (e) {
        // storage full: still show the page
      }
    }
    return res;
  });
  network.catch(() => {});
  let timer;
  const timeout = new Promise((resolve) => {
    timer = setTimeout(() => resolve(null), NAVIGATION_TIMEOUT_MS);
  });
  try {
    const first = await Promise.race([network, timeout]);
    if (first) return first;
  } catch (e) {
    // network failed: fall through to the cached page
  } finally {
    clearTimeout(timer);
  }
  const cached = (await cache.match("/index.html", { ignoreVary: true })) || (await cache.match("/", { ignoreVary: true }));
  if (cached) return cached;
  return network; // nothing cached: keep waiting for the network (or fail normally)
}

async function assetResponse(request) {
  const cache = await caches.open(CACHE_NAME);
  // ignoreVary: the page's request (CORS mode, Origin header) differs from the one the page-sent list used.
  const hit = await cache.match(request, { ignoreVary: true });
  if (hit) return hit;
  const res = await fetch(request);
  if (isCacheable(res)) {
    try {
      await cache.put(request, res.clone());
    } catch (e) {
      // storage full
    }
  }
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
  if (request.mode === "navigate") {
    event.respondWith(navigationResponse(request));
  } else if (url.pathname.indexOf("/assets/") === 0 && !request.headers.has("range")) {
    event.respondWith(assetResponse(request));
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
        const wanted = [];
        for (const raw of data.urls.slice(0, 200)) {
          if (typeof raw !== "string") continue;
          try {
            const u = new URL(raw, self.location.origin);
            if (u.origin === self.location.origin && isShellUrl(u.pathname)) wanted.push(u.pathname);
          } catch (e) {
            // skip
          }
        }
        await Promise.all(
          wanted.map(async (path) => {
            try {
              if (path.indexOf("/assets/") === 0 && (await cache.match(path, { ignoreVary: true }))) return;
              const res = await fetch(path);
              if (isCacheable(res)) await cache.put(path, res);
            } catch (e) {
              // skip this file
            }
          }),
        );
      } catch (e) {
        // ignore
      }
    })(),
  );
});
