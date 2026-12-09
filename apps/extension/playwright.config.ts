import { defineConfig } from "@playwright/test";

// Loads the built extension (.output/chrome-mv3) into Chromium; run `pnpm build` first.
export default defineConfig({
  testDir: "e2e",
  workers: 1,
});
