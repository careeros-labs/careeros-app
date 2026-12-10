import { defineConfig, devices } from "@playwright/test";

// Most tests run against the dev server on mocks (no API needed). Own ports, so a running `make web` is
// not reused. The CSP test runs against FastAPI serving a fresh production build, with the real headers,
// a real sign-in and a throwaway database.
const devPort = 5199;
const builtPort = 5198;
const smallScreens = "small-screens.spec.ts";
// These run against the served build: the real headers, CSP and service worker.
const servedBuild = ["csp.spec.ts", "pwa.spec.ts"];
const dev = `http://localhost:${devPort}`;

export default defineConfig({
  testDir: "e2e",
  projects: [
    {
      name: "desktop",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 }, baseURL: dev },
      testIgnore: [smallScreens, ...servedBuild],
    },
    // The small-screen pass: one run each at phone and tablet width.
    {
      name: "phone",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 390, height: 844 },
        isMobile: true,
        hasTouch: true,
        baseURL: dev,
      },
      testMatch: smallScreens,
    },
    {
      name: "tablet",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 820, height: 1180 },
        hasTouch: true,
        baseURL: dev,
      },
      testMatch: smallScreens,
    },
    {
      name: "served-build",
      testMatch: servedBuild,
      use: { ...devices["Desktop Chrome"], baseURL: `http://localhost:${builtPort}` },
    },
  ],
  webServer: [
    {
      command: `react-router dev --port ${devPort} --strictPort`,
      env: { VITE_API_MOCKS: "1" },
      url: dev,
    },
    {
      // Needs the local Postgres (make db); the script makes and later drops its own test database.
      command: `react-router build && sh e2e/served-api.sh ${builtPort}`,
      url: `http://localhost:${builtPort}/api/v1/health`,
      // SIGTERM, not the default SIGKILL, so the script can drop its database.
      gracefulShutdown: { signal: "SIGTERM", timeout: 10_000 },
    },
  ],
});
