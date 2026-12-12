// Tells the service worker which app files this page loaded, so the first visit also opens without signal.

const READY_TIMEOUT_MS = 10_000;

export function loadedShellUrls(): string[] {
  const urls = new Set<string>(["/", "/index.html", "/icon.svg"]);
  try {
    for (const entry of performance.getEntriesByType("resource")) {
      const u = new URL(entry.name, window.location.href);
      if (u.origin === window.location.origin && u.pathname.startsWith("/assets/")) urls.add(u.pathname);
    }
  } catch {
    // keep the fixed list
  }
  return Array.from(urls);
}

export async function primeAppShell(): Promise<void> {
  try {
    if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
    if (document.readyState !== "complete") {
      await new Promise<void>((resolve) => window.addEventListener("load", () => resolve(), { once: true }));
    }
    let timer: ReturnType<typeof setTimeout> | undefined;
    const timeout = new Promise<null>((resolve) => {
      timer = setTimeout(() => resolve(null), READY_TIMEOUT_MS);
    });
    const reg = await Promise.race([navigator.serviceWorker.ready, timeout]);
    clearTimeout(timer);
    const urls = loadedShellUrls();
    // The dev server serves /src files and no /assets/: nothing to keep then.
    if (!urls.some((u) => u.startsWith("/assets/"))) return;
    reg?.active?.postMessage({ type: "cache-urls", urls });
  } catch {
    // never block the app
  }
}
