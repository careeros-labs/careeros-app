import { expect, test } from "@playwright/test";
import path from "node:path";

// The build that would ship (`pnpm build`), not the test build.
const EXTENSION = path.resolve(import.meta.dirname, "../.output/chrome-mv3");

test("the shipped popup offers saving only, and says filling comes later", async ({
  playwright,
}) => {
  const context = await playwright.chromium.launchPersistentContext("", {
    channel: "chromium",
    args: [`--disable-extensions-except=${EXTENSION}`, `--load-extension=${EXTENSION}`],
  });
  // Never the real internet.
  await context.route("**/*", (route) =>
    route.request().url().startsWith("http") ? route.abort() : route.continue(),
  );
  const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
  const popup = await context.newPage();
  await popup.goto(`chrome-extension://${new URL(worker.url()).host}/popup.html`);
  await expect(popup.getByText("Filling forms comes soon. Saving jobs works now.")).toBeVisible();
  await expect(popup.getByRole("button", { name: "Save this job" })).toBeVisible();
  await expect(popup.getByRole("button", { name: "Sign in" })).toBeVisible();
  await expect(popup.getByRole("button", { name: "Fill this page" })).toHaveCount(0);
  await expect(popup.getByText("Fill settings")).toHaveCount(0);
  await expect(popup.getByText(/Ravi/)).toHaveCount(0);
  await context.close();
});
