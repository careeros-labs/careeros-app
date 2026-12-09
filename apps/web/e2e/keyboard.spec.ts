import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi moves around with the keyboard only", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();

  // The palette: open, filter, arrow down, Enter.
  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog", { name: "Command palette" });
  await expect(palette).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Go to or search" })).toBeFocused();
  await expectNoSeriousAccessibilityProblems(page);
  await page.keyboard.type("app");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/applications");
  await expect(palette).toBeHidden();

  // Esc closes it; the top bar's Search button opens it too.
  await page.getByRole("button", { name: /Search/ }).click();
  await expect(palette).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(palette).toBeHidden();

  // G then J goes to Jobs, but not while typing in a field.
  await page.keyboard.press("g");
  await page.keyboard.press("j");
  await expect(page).toHaveURL("/jobs");
  await page.getByRole("searchbox", { name: "Search jobs" }).focus();
  await page.keyboard.type("gt");
  await expect(page).toHaveURL(/\/jobs/);

  // Cmd/Ctrl+B folds the sidebar, and the fold is remembered after a reload.
  await page.locator("body").click({ position: { x: 600, y: 10 } });
  await page.keyboard.press("Control+b");
  await expect(page.getByRole("button", { name: "Expand the sidebar" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Expand the sidebar" })).toBeVisible();
});
