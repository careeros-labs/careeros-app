import { defineConfig } from "vitest/config";

// Separate from vite.config.ts: the React Router plugin builds the app; tests do not need it.
export default defineConfig({
  test: { environment: "happy-dom", include: ["app/**/*.test.{ts,tsx}"] },
});
