import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(async ({ page }) => {
  await skipWelcome(page);
  await page.addInitScript(() => localStorage.setItem("careeros.mock.admin", "1"));
});

test("Lina adds one suggested board and dismisses another", async ({ page }) => {
  await page.goto("/settings");
  const suggested = page.getByRole("region", { name: "Suggested boards" });
  await expect(suggested.getByRole("listitem")).toHaveCount(2);
  await expect(
    suggested.getByText("2 jobs link here: 1 public, 1 saved by people (not shown).", {
      exact: false,
    }),
  ).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await suggested.getByRole("button", { name: "Add Samlabs" }).click();
  await expect(suggested.getByRole("listitem")).toHaveCount(1);
  const sources = page.getByRole("region", { name: "Job sources" });
  await expect(sources.getByText("4 boards: 2 OK, 1 failing, 1 paused.")).toBeVisible();

  await suggested.getByRole("button", { name: "Dismiss Priya" }).click();
  await expect(suggested.getByText(/No suggestions right now/)).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
