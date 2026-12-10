import { type Page, expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

async function expectFitsAndPasses(page: Page) {
  const wider = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
  );
  expect(wider, "the page scrolls sideways").toBe(false);
  await expectNoSeriousAccessibilityProblems(page);
}

test("the contract page fits a phone and a desktop and passes the accessibility check", async ({
  page,
}) => {
  await page.goto("/money?tab=contracts");
  await page.getByRole("link", { name: "Open Example Bank" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Example Bank" })).toBeVisible();
  await page
    .getByRole("region", { name: "Contract terms" })
    .getByLabel("pay when paid")
    .selectOption("ask");
  await expectFitsAndPasses(page);

  // A week and an extension, so the lists on the page have rows.
  const timesheets = page.getByRole("region", { name: "Timesheets" });
  await timesheets.getByLabel("Week starting (a Monday)").fill("2027-03-01");
  await timesheets.getByLabel("Hours").fill("40");
  await timesheets.getByRole("button", { name: "Add week" }).click();
  await expect(timesheets.getByRole("button", { name: "Mark submitted" })).toBeVisible();
  const extend = page.getByRole("form", { name: "Extend the contract" });
  await extend.getByLabel("New end date").fill("2027-12-31");
  await extend.getByRole("button", { name: "Save extension" }).click();
  await expect(page.getByText("Extended")).toBeVisible();
  await expectFitsAndPasses(page);

  await page.setViewportSize({ width: 390, height: 844 });
  await expectFitsAndPasses(page);
  await page.getByRole("link", { name: "All contracts" }).click();
  await expect(page.getByRole("link", { name: "Open Example Bank" })).toBeVisible();
  await expectFitsAndPasses(page);
});
