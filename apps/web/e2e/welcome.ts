import type { Page } from "@playwright/test";

/** Marks the welcome steps as already offered, for tests that start on another page. */
export async function skipWelcome(page: Page) {
  await page.addInitScript(() => localStorage.setItem("careeros.welcome-offered", "1"));
}
