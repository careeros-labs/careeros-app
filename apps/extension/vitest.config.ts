import { defineConfig } from "vitest/config";

// Separate from wxt.config.ts: the page logic is tested on its own, without building the extension.
export default defineConfig({
  test: { environment: "node", include: ["lib/**/*.test.ts"] },
});
