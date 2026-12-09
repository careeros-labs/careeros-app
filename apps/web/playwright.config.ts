import { defineConfig, devices } from "@playwright/test";

// e2e tests against the dev server on mocks (no API needed). Own port so a running `make web` is not reused.
const port = 5199;
const smallScreens = "small-screens.spec.ts";

export default defineConfig({
  testDir: "e2e",
  use: { baseURL: `http://localhost:${port}` },
  projects: [
    {
      name: "desktop",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
      testIgnore: smallScreens,
    },
    // The small-screen pass: one run each at phone and tablet width.
    {
      name: "phone",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 390, height: 844 },
        isMobile: true,
        hasTouch: true,
      },
      testMatch: smallScreens,
    },
    {
      name: "tablet",
      use: { ...devices["Desktop Chrome"], viewport: { width: 820, height: 1180 }, hasTouch: true },
      testMatch: smallScreens,
    },
  ],
  webServer: {
    command: `react-router dev --port ${port} --strictPort`,
    env: { VITE_API_MOCKS: "1" },
    url: `http://localhost:${port}`,
  },
});
