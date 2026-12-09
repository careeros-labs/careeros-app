import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi exports all his data and downloads the file", async ({ page }) => {
  await page.goto("/settings");
  const section = page.getByRole("region", { name: "Your data" });
  await section.getByRole("button", { name: "Export all my data" }).click();
  await expect(section.getByText(/Preparing your file/)).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  const link = section.getByRole("link", { name: "Download my data (JSON)" });
  await expect(link).toBeVisible({ timeout: 10_000 });
  await expect(section.getByText(/The link works for 24 hours/)).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
  const saving = page.waitForEvent("download");
  await link.click();
  expect((await saving).suggestedFilename()).toBe("careeros-export.json");
});
