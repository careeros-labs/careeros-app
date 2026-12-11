import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

// The dark look is chosen here, so the axe checks below run on the dark colours.
test("Settings offers the dark look; Today, Jobs and Settings stay readable in it", async ({
  page,
}) => {
  await page.goto("/settings");
  await expect(page.getByRole("heading", { level: 1, name: "Settings" })).toBeVisible();
  await expect(page.getByText("ravi@example.com").last()).toBeVisible();
  await page.getByRole("radio", { name: "Dark" }).check();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Today" }).click();
  await expect(page.getByRole("heading", { name: "Finish setting up" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  await expect(page.getByRole("region", { name: "Contract facts" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
