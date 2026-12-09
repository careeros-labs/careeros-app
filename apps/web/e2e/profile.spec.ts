import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi sets a C2C floor of $65/hr and Jobs then shows why each job fits", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/me");
  await page.getByRole("textbox", { name: "C2C lowest pay" }).fill("65");
  await page.getByRole("combobox", { name: "C2C pay per" }).selectOption("hour");
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByText("Saved. Jobs now show how well they fit you.")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
  const first = page.getByRole("list", { name: "Jobs" }).getByRole("link").first();
  await expect(first).toContainText("86 · Excellent");
  await first.click();

  const why = page.getByRole("region", { name: "Why this job: 86 · Excellent" });
  await expect(why).toContainText("Matches: Pay from $70/hour meets your C2C floor of $65/hour.");
  await expectNoSeriousAccessibilityProblems(page);
});
