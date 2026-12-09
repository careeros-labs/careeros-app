import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Today shows what waits, the best new jobs and the interviews coming up", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();
  for (const name of ["Waiting on you", "Best new jobs for you", "Coming up"]) {
    await expect(page.getByRole("region", { name })).toBeVisible();
  }
  const comingUp = page.getByRole("region", { name: "Coming up" });
  await expect(comingUp.getByRole("link", { name: "Java Backend Developer" })).toBeVisible();
  await expect(page.getByText("You're done for today.")).toHaveCount(0);
  await expectNoSeriousAccessibilityProblems(page);
});

test("Ravi opens the weekly review from Autopilot and switches the period", async ({ page }) => {
  await page.goto("/");
  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Autopilot" })
    .click();
  await expect(page).toHaveURL("/autopilot");
  await expect(page.getByText("Not enough data yet (9 of 23)")).toBeVisible();
  await expect(
    page.getByText("We are 95% sure the real rate is between 22% and 59%."),
  ).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("button", { name: "90 days" }).click();
  await expect(page).toHaveURL("/autopilot?days=90");
  await expect(page.getByText("39% (28-51%) · 25 of 64")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("button", { name: "Autopilot runs" }).click();
  await expect(page.getByText("Autopilot runs: coming soon.")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
