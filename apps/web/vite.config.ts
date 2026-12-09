import { reactRouter } from "@react-router/dev/vite";
import tailwindcss from "@tailwindcss/vite";
import { msw } from "msw/vite";
import { defineConfig } from "vite";

export default defineConfig({
  // msw() serves the mock worker script in dev only; it is not emitted because the app never imports virtual:msw.
  plugins: [tailwindcss(), reactRouter(), msw()],
  // In dev, the API runs on :8000; one origin in production.
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/auth": "http://127.0.0.1:8000" } },
});
