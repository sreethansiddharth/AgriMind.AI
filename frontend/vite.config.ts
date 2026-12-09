import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The dev server proxies /api to FastAPI so cookies stay same-origin (no third-party cookie issues).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // AGRIMIND_API_PORT lets the backend run elsewhere when 8000 is taken by another app.
    proxy: { "/api": { target: `http://localhost:${process.env.AGRIMIND_API_PORT || 8000}`, changeOrigin: false } },
  },
});
