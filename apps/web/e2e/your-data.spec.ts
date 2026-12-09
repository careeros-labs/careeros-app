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

test("Ravi asks to delete his account, reads what goes, then cancels the deletion", async ({
  page,
}) => {
  await page.goto("/settings");
  const section = page.getByRole("region", { name: "Your data" });
  await section.getByRole("button", { name: "Delete my account…" }).click();
  const dialog = page.getByRole("dialog", { name: "Delete your account?" });
  await expect(dialog.getByText(/browser extension is signed out now/)).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Keep my account" })).toBeFocused();
  await expectNoSeriousAccessibilityProblems(page);

  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await section.getByRole("button", { name: "Delete my account…" }).click();
  await dialog.getByRole("button", { name: "Delete my account" }).click();
  await expect(dialog).toBeHidden();
  await expect(section.getByText(/Your account will be deleted on/)).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await section.getByRole("button", { name: "Cancel deletion" }).click();
  await expect(section.getByText("Deletion cancelled. Your account stays.")).toBeVisible();
});
