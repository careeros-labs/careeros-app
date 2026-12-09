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
