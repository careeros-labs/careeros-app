import { defineConfig } from "vitest/config";

// Node by default, so a test proves the rules load without a browser; DOM tests opt in per file.
export default defineConfig({
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
