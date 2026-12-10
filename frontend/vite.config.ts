import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The dev server proxies /api to FastAPI so cookies stay same-origin (no third-party cookie issues).
// `npm run preview` (the built app) uses the same proxy. Only preview may go on a tunnel, never the dev server:
// set AGRIMIND_TUNNEL_HOST to the tunnel's host name so preview accepts it.
export default defineConfig({
  plugins: [react()],
  preview: { allowedHosts: process.env.AGRIMIND_TUNNEL_HOST ? [process.env.AGRIMIND_TUNNEL_HOST] : undefined },
  server: {
    port: 5173,
    // AGRIMIND_API_PORT lets the backend run elsewhere when 8000 is taken by another app.
    proxy: { "/api": { target: `http://localhost:${process.env.AGRIMIND_API_PORT || 8000}`, changeOrigin: false } },
  },
});
