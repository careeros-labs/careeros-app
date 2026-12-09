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

  // The C2C-only job also shows the rule-of-thumb W2 estimate and the floor check.
  const contract = page.getByRole("link", { name: /Python Developer/ });
  await expect(contract).toContainText("≈ $53–60/hr W2 (rule of thumb) · Meets your $65 C2C floor");

  const why = page.getByRole("region", { name: "Why this job: 86 · Excellent" });
  await expect(why).toContainText("Matches: Pay from $70/hour meets your C2C floor of $65/hour.");
  await expectNoSeriousAccessibilityProblems(page);

  await contract.click();
  const facts = page.getByRole("region", { name: "Contract facts" });
  await facts.getByText("How we estimate").click();
  await expect(facts).toContainText("$70/hr C2C ≈ $53–60/hr W2");
  await expect(facts).toContainText("not tax advice");
  await expectNoSeriousAccessibilityProblems(page);
});
