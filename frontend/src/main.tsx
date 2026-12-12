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
import { registerAppWorker } from "./lib/push";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      // Retry transient network failures (slow rural connections), never auth/permission errors.
      retry: (count, err) => err instanceof ApiError && (err.status === 0 || err.status >= 500) && count < 2,
    },
  },
});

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
  try {
    const last = Number(sessionStorage.getItem("am_preload_reload") || 0);
    if (Date.now() - last < 60_000) return; // already reloaded a moment ago: never loop
    sessionStorage.setItem("am_preload_reload", String(Date.now()));
  } catch {
    return;
  }
  window.location.reload();
});
