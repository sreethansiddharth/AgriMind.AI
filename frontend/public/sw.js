// AgriMind service worker: shows push notifications and opens the app when one is tapped.
// Plain classic script (no imports, no build step). No fetch handler: nothing is cached here.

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
