import { reactRouter } from "@react-router/dev/vite";
import tailwindcss from "@tailwindcss/vite";
import { msw } from "msw/vite";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  // In dev the API runs on :8000 unless CAREEROS_API_URL says otherwise (a second stack side by side).
  const api = loadEnv(mode, ".", "CAREEROS_").CAREEROS_API_URL ?? "http://127.0.0.1:8000";
  return {
    // msw() serves the mock worker script in dev only; it is not emitted because the app never imports virtual:msw.
    plugins: [tailwindcss(), reactRouter(), msw()],
    server: {
      // One origin in production.
      proxy: { "/api": api, "/auth": api },
      // The e2e run builds the app while the dev server runs; a new build must not reload dev pages.
      watch: { ignored: ["**/build/**"] },
    },
    // Vite only finds these on the first page load, then re-bundles and reloads the page, which breaks a
    // module import still in flight (cold e2e runs failed with "Failed to fetch dynamically imported module").
    optimizeDeps: { include: ["@tanstack/react-query", "lucide-react", "msw", "msw/browser"] },
  };
});
