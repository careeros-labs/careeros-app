import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Today shows its three blocks, each saying plainly when it is empty", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();
  for (const name of ["Waiting on you", "Best new jobs for you", "Coming up"]) {
    await expect(page.getByRole("region", { name })).toBeVisible();
  }
  const line = page.getByRole("region", { name: "Today in one line" });
  await expect(line).toContainText("1 follow-up due");
  // The demo's work status answer waits for "still true", and Today puts that first.
  await expect(line).toContainText("Start by confirming your answers are still true.");
  const comingUp = page.getByRole("region", { name: "Coming up" });
  await expect(comingUp.getByText("No interviews in the next 7 days.")).toBeVisible();
  await expect(page.getByText("You're done for today.")).toHaveCount(0);
  await expectNoSeriousAccessibilityProblems(page);
});

test("Ravi opens the weekly review from Autopilot and switches the period", async ({ page }) => {
  await page.goto("/");
  // Autopilot left the main nav: Settings links to it.
  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Settings" })
    .click();
  await page.getByRole("link", { name: "Autopilot rules and runs" }).click();
  await expect(page).toHaveURL("/autopilot");
  await expect(page.getByText("Not enough data yet (9 of 23)")).toBeVisible();
  await expect(
    page.getByText("We are 95% sure the real rate is between 22% and 59%."),
  ).toBeVisible();
  const signals = page.getByRole("region", { name: "Do the signals predict anything?" });
  await expect(signals.getByRole("table", { name: "Fit" })).toContainText("3 of 5");
  const whatIf = page.getByRole("region", { name: "What if you widened your search?" });
  await expect(whatIf).toContainText("If any tax term were fine: 2 more");
  await expectNoSeriousAccessibilityProblems(page);

  const effort = page.getByRole("region", { name: "Where your effort goes" });
  await expect(effort.getByRole("row", { name: /Staffing vendor/ })).toContainText("51%");
  await effort.getByRole("button", { name: "Approve this split" }).click();
  await expect(effort.getByRole("button", { name: "Approve this split" })).toHaveCount(0);
  await expect(effort.getByRole("row", { name: /Staffing vendor/ })).toContainText("51%");
  await expectNoSeriousAccessibilityProblems(page);

  const paths = page.getByRole("region", { name: "Which path your records point to" });
  await expect(paths).toContainText("Suggestion: look at Data roles first.");
  await expect(paths.getByRole("link", { name: /O\*NET OnLine/ })).toBeVisible();

  await page.getByRole("button", { name: "90 days" }).click();
  await expect(page).toHaveURL("/autopilot?days=90");
  await expect(page.getByText("39% (28-51%) · 25 of 64")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("button", { name: "Autopilot runs" }).click();
  await expect(page.getByRole("button", { name: "Prepare today's list" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
