import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi turns on Careful mode, prepares today's list and marks one job applied", async ({
  page,
}) => {
  await page.goto("/autopilot?tab=runs");
  await expect(page.getByText(/Careful mode: nothing is sent without your click/)).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("button", { name: "Prepare today's list" }).click();
  await expect(
    page.getByText("Autopilot is off. Turn on Careful mode to prepare a list."),
  ).toBeVisible();

  await page.getByRole("radio", { name: /^Careful/ }).check();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Settings saved.")).toBeVisible();
  await page.getByRole("button", { name: "Prepare today's list" }).click();
  await expect(page.getByText("Prepared 2 jobs for you. Skipped 1 for your safety.")).toBeVisible();
  await expect(page.getByText(/security clearance/)).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("button", { name: /^Ready for you 1/ }).click();
  await expect(page).toHaveURL("/autopilot?tab=runs&state=ready_for_you");
  await page.getByRole("button", { name: "I applied to Java Developer" }).click();
  await expect(page.getByRole("button", { name: /^Submitted 1/ })).toBeVisible();

  await page.getByRole("button", { name: "Pause for 7 days" }).click();
  await expect(page.getByRole("status", { name: "Autopilot is paused" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
