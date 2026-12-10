import { defineConfig } from "vitest/config";

// Separate from vite.config.ts: the React Router plugin builds the app; tests do not need it.
export default defineConfig({
  test: {
    environment: "happy-dom",
    // A desktop-wide window, so the Jobs list and the job show side by side.
    environmentOptions: { happyDOM: { width: 1280 } },
    include: ["app/**/*.test.{ts,tsx}"],
    setupFiles: ["./vitest.setup.ts"],
  },
});
