import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { ToastProvider } from "./components/Toast";
import "./index.css";
import { ApiError } from "./lib/api";
import { I18nProvider } from "./lib/i18n";
import { primeAppShell } from "./lib/appShell";
import { startOfflineSaving } from "./lib/offline/persist";
import { startQueue } from "./lib/offline/queue";
import { isOnline } from "./lib/offline/status";
import { registerAppWorker } from "./lib/push";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      // networkMode "always": with the default ("online") a query that starts while offline is PAUSED, never fails: it has no
      // data and no error, so pages either spin forever or read `data.items` of undefined. "always" makes every query run, so
      // offline it fails at once with ApiError status 0 and the page shows "This needs a signal." (ErrorNotice), or the saved
      // copy when one exists. The same setting is used for mutations, so a save offline fails clearly instead of hanging.
      networkMode: "always",
      // Saved data is not asked for again while offline (it would only turn into an error); online it refetches when stale.
      refetchOnMount: (query) => isOnline() || query.state.data === undefined,
      // Retry transient network failures (slow rural connections), never auth/permission errors.
      retry: (count, err) => err instanceof ApiError && (err.status === 0 || err.status >= 500) && count < 2,
    },
    mutations: { networkMode: "always" },
  },
});
startOfflineSaving(queryClient);
startQueue(queryClient);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <BrowserRouter>
          <ToastProvider>
            <App />
          </ToastProvider>
        </BrowserRouter>
      </I18nProvider>
    </QueryClientProvider>
  </StrictMode>,
);

void registerAppWorker().then(primeAppShell);

// After a deploy an old open tab asks for hashed files that no longer exist: reload once to get the new app.
window.addEventListener("vite:preloadError", () => {
  if (!navigator.onLine) return; // offline a reload only fails: the saved app stays as it is
  try {
    const last = Number(sessionStorage.getItem("am_preload_reload") || 0);
    if (Date.now() - last < 60_000) return; // already reloaded a moment ago: never loop
    sessionStorage.setItem("am_preload_reload", String(Date.now()));
  } catch {
    return;
  }
  window.location.reload();
});
