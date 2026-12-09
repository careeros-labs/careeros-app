import { defineConfig, devices } from "@playwright/test";

// Most tests run against the dev server on mocks (no API needed). Own ports, so a running `make web` is
// not reused. The CSP test runs against FastAPI serving a fresh production build, with the real headers.
const devPort = 5199;
const builtPort = 5198;
const smallScreens = "small-screens.spec.ts";
const csp = "csp.spec.ts";
const dev = `http://localhost:${devPort}`;

export default defineConfig({
  testDir: "e2e",
  projects: [
    {
      name: "desktop",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 }, baseURL: dev },
      testIgnore: [smallScreens, csp],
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
      testMatch: csp,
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
      command:
        `react-router build && CAREEROS_WEB_DIR="$PWD/build/client" env -u VIRTUAL_ENV ` +
        `uv --directory ../api run uvicorn careeros_api.main:app --port ${builtPort}`,
      url: `http://localhost:${builtPort}/api/v1/health`,
    },
  ],
});
