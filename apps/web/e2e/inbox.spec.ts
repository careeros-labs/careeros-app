import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("careeros.mock.mail", "1"));
  await skipWelcome(page);
});

test("Inbox: list and mail side by side, E marks done with Undo", async ({ page }) => {
  await page.goto("/inbox");
  const rows = page.locator("[data-list-item]");
  await expect(rows).toHaveCount(3);
  await page.getByRole("link", { name: "C2C Sr Data Engineer, Charlotte NC" }).click();
  const pane = page.getByRole("region", { name: "Open mail" });
  await expect(pane.getByRole("region", { name: "Deal facts" })).toContainText("Example Bank");
  await expect(rows).toHaveCount(3); // the list stays beside the mail
  await expectNoSeriousAccessibilityProblems(page);
  await page.screenshot({ path: "test-results/inbox-1440.png" });

  await page.keyboard.press("j");
  await page.keyboard.press("e");
  await expect(rows).toHaveCount(2);
  await page.getByRole("button", { name: /^Undo/ }).click();
  await expect(rows).toHaveCount(3);
});

test("Inbox: Track this job makes the application at once, and Undo takes it back", async ({
  page,
}) => {
  await page.goto("/inbox");
  await page.getByRole("link", { name: "C2C Sr Data Engineer, Charlotte NC" }).click();
  const pane = page.getByRole("region", { name: "Open mail" });
  await pane.getByRole("button", { name: "Track this job" }).click();
  const done = pane.getByLabel("Tracked");
  await expect(done).toContainText("Saved as Screening");
  await expect(done.getByRole("link", { name: "Open application" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
  await done.getByRole("button", { name: "Undo" }).click();
  await expect(pane.getByRole("button", { name: "Track this job" })).toBeVisible();
});
