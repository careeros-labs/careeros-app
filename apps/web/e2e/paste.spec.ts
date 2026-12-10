import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi pastes a job post from a Telegram group and opens it", async ({ page }) => {
  await page.goto("/jobs");
  await page.getByText("More ▾").click();
  await page.getByRole("link", { name: "Paste a job post" }).click();
  await expect(page).toHaveURL("/jobs/paste");
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByLabel("The post, as you copied it").fill("Good morning everyone!");
  await page.getByRole("button", { name: "Save as a private job" }).click();
  await expect(page.getByText(/No job could be read from that text/)).toBeVisible();

  await page
    .getByLabel("The post, as you copied it")
    .fill("Role: Senior Data Engineer\nRate: $70/hr C2C\nDuration: 6 months");
  await page.getByRole("button", { name: "Save as a private job" }).click();
  await expect(page.getByRole("link", { name: "Open Senior Data Engineer" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
