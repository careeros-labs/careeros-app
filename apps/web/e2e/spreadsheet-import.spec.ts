import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi brings in his tracking spreadsheet after checking the preview", async ({ page }) => {
  await page.goto("/applications");
  await page.getByRole("link", { name: "Import from a spreadsheet" }).click();
  await expect(page).toHaveURL("/applications/import");
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByLabel("Spreadsheet (.csv or .xlsx, up to 2 MB)").setInputFiles({
    name: "tracker.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("Company,Role\nExample Bank,Data Engineer\n"),
  });
  await expect(page.getByRole("row", { name: /Data Engineer/ })).toContainText("Add");
  await expect(page.getByRole("row", { name: /Analyst/ })).toContainText(
    "Skip: no company or job title",
  );
  await page.getByLabel("Notes").selectOption("Recruiter");
  await expect(page.getByLabel("Notes")).toHaveValue("Recruiter");
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("button", { name: "Import 2 applications" }).click();
  await expect(page.getByText("Imported 2 applications.")).toBeVisible();
});
