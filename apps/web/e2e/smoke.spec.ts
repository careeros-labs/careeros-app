import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("opens Today, then Jobs from the sidebar", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();
  // The mock worker answers the API, so no API server is needed; a new user is asked to set up first.
  await expect(page.getByRole("heading", { name: "Finish setting up" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Applications waiting on you" })).toBeVisible();

  await expect(page).toHaveTitle("Today · CareerOS");
  await expectNoSeriousAccessibilityProblems(page);

  // Collapsed to icons, the links keep their names for screen readers.
  await page.getByRole("button", { name: "Collapse the sidebar" }).click();
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
  await expect(page).toHaveURL("/jobs");
  await expect(page).toHaveTitle("Jobs · CareerOS");
  await expect(page.getByRole("heading", { level: 1, name: "Jobs" })).toBeVisible();
  // The List view is the default; the cards are one click away.
  await expect(page.getByRole("list", { name: "Jobs" }).getByRole("link").first()).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
