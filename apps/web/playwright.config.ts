import { defineConfig, devices } from "@playwright/test";

// One smoke test against the dev server on mocks (no API needed). Own port so a running `make web` is not reused.
const port = 5199;

export default defineConfig({
  testDir: "e2e",
  use: { baseURL: `http://localhost:${port}` },
  projects: [{ name: "chromium", use: devices["Desktop Chrome"] }],
  webServer: {
    command: `react-router dev --port ${port} --strictPort`,
    env: { VITE_API_MOCKS: "1" },
    url: `http://localhost:${port}`,
  },
});
