import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi moves two applications at once, undoes it, tags one and saves the view", async ({
  page,
}) => {
  await page.goto("/jobs");
  const jobs = page.getByRole("list", { name: "Jobs" });
  for (const title of ["Senior Data Engineer", "Java Backend Developer"]) {
    await jobs.getByRole("link", { name: title }).first().click();
    await page.getByRole("button", { name: `Save ${title}` }).click();
    await expect(page.getByRole("link", { name: "Open in Applications" })).toBeVisible();
  }
  await page.getByRole("link", { name: "Open in Applications" }).click();
  await expect(page).toHaveURL(/\/applications/); // Jobs has its own Table button
  await page.getByRole("button", { name: "Table" }).click(); // rounds, history and bulk live in the table

  await page.getByRole("checkbox", { name: "Select all shown" }).check();
  await expect(page.getByText("2 selected")).toBeVisible();
  await page.getByRole("combobox", { name: "Move to" }).selectOption("applied");
  await expectNoSeriousAccessibilityProblems(page);
  await page.getByRole("button", { name: "Move", exact: true }).click();
  await expect(page.getByText("Moved 2 to Applied.")).toBeVisible();
  const stage = page.getByRole("combobox", { name: "Stage for Java Backend Developer" });
  await expect(stage).toHaveValue("applied");

  await page.getByRole("button", { name: "Undo" }).click();
  await expect(stage).toHaveValue("saved");

  await page.getByRole("checkbox", { name: "Select Java Backend Developer" }).check();
  await page.getByRole("textbox", { name: "Tag", exact: true }).fill("referral");
  await page.getByRole("button", { name: "Add tag" }).click();
  await expect(page.getByText("Tagged 1 “referral”.")).toBeVisible();

  await page.getByRole("textbox", { name: "Only the tag" }).fill("referral");
  await page.getByRole("button", { name: "Filter" }).click();
  await expect(page.getByRole("checkbox", { name: "Select Senior Data Engineer" })).toHaveCount(0);
  await page.getByRole("textbox", { name: "Name for this view" }).fill("Referrals");
  await page.getByRole("button", { name: "Save view" }).click();
  await expect(page.getByRole("combobox", { name: "Saved view" })).toHaveValue(/.+/);
  await expectNoSeriousAccessibilityProblems(page);

  // A reload would forget the mock's saved rows, so the filter is cleared on the page.
  await page.getByRole("button", { name: "Remove the filter: tag referral" }).click();
  await expect(page).toHaveURL("/applications?view=table");
  await page.getByRole("combobox", { name: "Saved view" }).selectOption({ label: "Referrals" });
  await expect(page).toHaveURL("/applications?view=table&tag=referral");
});
