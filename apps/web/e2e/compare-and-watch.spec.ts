import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi compares two jobs side by side, and the link keeps them", async ({ page }) => {
  await page.goto("/jobs");
  // The pick goes into the address first, then the box shows it.
  for (const title of ["Senior Data Engineer", "Java Backend Developer"]) {
    const box = page.getByRole("checkbox", { name: `Compare ${title}` });
    await box.click();
    await expect(box).toBeChecked();
  }
  await page.getByRole("link", { name: "Compare side by side" }).click();
  await expect(page).toHaveURL(/\/jobs\/compare\?ids=/);
  await expect(page.getByRole("heading", { level: 1, name: "Compare jobs" })).toBeVisible();
  await expect(page.getByRole("columnheader")).toHaveCount(3);
  await expect(page.getByRole("rowheader", { name: "Pay" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.reload();
  await expect(page.getByRole("columnheader")).toHaveCount(3);
});

test("Ravi watches a company and sees only its jobs", async ({ page }) => {
  await page.goto("/saved-searches");
  await page.getByLabel("Company or skill").fill("Acme Analytics");
  await page.getByRole("button", { name: "Watch" }).click();
  await expect(page.getByText("Watching Acme Analytics.")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
  await expect(page.getByText("Watching: Acme Analytics").first()).toBeVisible();
  await page.getByRole("button", { name: /^Filters/ }).click();
  await page.getByRole("button", { name: "Only watched" }).click();
  await expect(page).toHaveURL(/watched=true/);
  const rows = page.getByRole("list", { name: "Jobs" }).getByRole("link");
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText("Senior Data Engineer");
  await expectNoSeriousAccessibilityProblems(page);
});
