import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi adds two offers, compares them, accepts one and undoes it", async ({ page }) => {
  await page.goto("/money");
  for (const [client, rate] of [
    ["Example Bank", "85"],
    ["Example Shop", "95"],
  ] as const) {
    await page.getByRole("button", { name: "Add an offer" }).click();
    const form = page.getByRole("form", { name: "Add an offer" });
    await form.getByLabel("Vendor", { exact: true }).fill("Arjun Staffing");
    await form.getByLabel("End client").fill(client);
    await form.getByLabel("Rate").fill(rate);
    await form.getByLabel("Length in months").fill("6");
    await form.getByRole("button", { name: "Save offer" }).click();
    await expect(page.getByRole("article", { name: client })).toBeVisible();
  }
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("checkbox", { name: "Compare Example Bank" }).check();
  await page.getByRole("checkbox", { name: "Compare Example Shop" }).check();
  await page.getByRole("button", { name: "Compare 2 offers" }).click();
  const table = page.getByRole("table", { name: "Offers side by side" });
  await expect(table.getByRole("row")).toHaveCount(3);
  await expectNoSeriousAccessibilityProblems(page);

  const bank = page.getByRole("article", { name: "Example Bank" });
  await bank.getByRole("button", { name: "Accept" }).click();
  await expect(bank.getByText("Accepted. Contract made.")).toBeVisible();
  await bank.getByRole("button", { name: "Undo" }).click();
  await expect(bank.getByRole("button", { name: "Accept" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});

test("Ravi accepts an offer, then checks the contract's terms and extends it", async ({ page }) => {
  await page.goto("/money");
  await page.getByRole("button", { name: "Add an offer" }).click();
  const form = page.getByRole("form", { name: "Add an offer" });
  await form.getByLabel("Vendor", { exact: true }).fill("Arjun Staffing");
  await form.getByLabel("End client").fill("Example Insurer");
  await form.getByLabel("Rate").fill("80");
  await form.getByRole("button", { name: "Save offer" }).click();
  await page
    .getByRole("article", { name: "Example Insurer" })
    .getByRole("button", { name: "Accept" })
    .click();

  await page.getByRole("button", { name: "Contracts" }).click();
  await page.getByRole("link", { name: "Open Example Insurer" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Example Insurer" })).toBeVisible();
  const terms = page.getByRole("region", { name: "Contract terms" });
  await terms.getByLabel("pay when paid").selectOption("ask");
  await expect(terms.getByText("1 of 11 checked · 1 to ask")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  const timesheets = page.getByRole("region", { name: "Timesheets" });
  await timesheets.getByLabel("Week starting (a Monday)").fill("2027-03-01");
  await timesheets.getByLabel("Hours").fill("40");
  await timesheets.getByRole("button", { name: "Add week" }).click();
  await timesheets.getByRole("button", { name: "Mark submitted" }).click();
  await expect(timesheets.getByText("Submitted", { exact: true })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  const extend = page.getByRole("form", { name: "Extend the contract" });
  await extend.getByLabel("New end date").fill("2027-12-31");
  await extend.getByRole("button", { name: "Save extension" }).click();
  await expect(page.getByText("Extended")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
