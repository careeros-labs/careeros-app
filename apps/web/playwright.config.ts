import { defineConfig, devices } from "@playwright/test";

// The smoke test runs against the dev server on mocks (no API needed). Own ports, so a running `make web` is
// not reused. The CSP test runs against FastAPI serving a fresh production build, with the real headers.
const devPort = 5199;
const builtPort = 5198;

export default defineConfig({
  testDir: "e2e",
  projects: [
    {
      name: "chromium",
      testIgnore: "csp.spec.ts",
      use: { ...devices["Desktop Chrome"], baseURL: `http://localhost:${devPort}` },
    },
    {
      name: "served-build",
      testMatch: "csp.spec.ts",
      use: { ...devices["Desktop Chrome"], baseURL: `http://localhost:${builtPort}` },
    },
  ],
  webServer: [
    {
      command: `react-router dev --port ${devPort} --strictPort`,
      env: { VITE_API_MOCKS: "1" },
      url: `http://localhost:${devPort}`,
    },
    {
      command:
        `react-router build && CAREEROS_WEB_DIR="$PWD/build/client" env -u VIRTUAL_ENV ` +
        `uv --directory ../api run uvicorn careeros_api.main:app --port ${builtPort}`,
      url: `http://localhost:${builtPort}/api/v1/health`,
    },
  ],
});
