import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi opens an agency's job and sees where to apply at the source", async ({ page }) => {
  await page.goto("/jobs?view=cards");
  await page.getByRole("link", { name: "Details for Java Backend Developer" }).click();
  const section = page.getByRole("region", { name: "Apply at the source" });
  await expect(section.getByText("Both postings give requisition ID EB-4521.")).toBeVisible();
  await expect(section.getByRole("link", { name: "Apply on Example Bank's site" })).toHaveAttribute(
    "href",
    "https://careers.example.com/example-bank/jobs/4521/apply",
  );
  await expectNoSeriousAccessibilityProblems(page);
});
