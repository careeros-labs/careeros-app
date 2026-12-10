import { type Page, expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

async function logRtr(page: Page, vendor: string) {
  await page.getByRole("button", { name: "Log an RTR" }).click();
  const form = page.getByRole("form", { name: "Log an RTR" });
  await form.getByLabel("Vendor", { exact: true }).fill(vendor);
  await form.getByLabel("Job title").fill("Senior Data Engineer");
  await form.getByLabel("End client", { exact: true }).fill("Example Bank");
  await form.getByLabel("Rate per hour ($)").fill("70");
  await form.getByRole("button", { name: "Save RTR" }).click();
}

test("Ravi logs an RTR, and a second vendor for the same opening is stopped with Keep", async ({
  page,
}) => {
  await page.goto("/network?tab=rtr");
  await expect(page.getByText(/Right to represent/)).toBeVisible();
  await logRtr(page, "Arjun Staffing");
  await expect(page.getByRole("article", { name: "Senior Data Engineer" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await logRtr(page, "Meera Tech");
  const notice = page.getByRole("alertdialog", { name: "Maybe the same job" });
  await expect(notice).toBeVisible();
  await expect(notice.getByText("Arjun Staffing", { exact: true })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
  await notice.getByRole("button", { name: "Keep Arjun Staffing" }).click();

  await expect(notice).toBeHidden();
  await expect(page.getByRole("article", { name: "Senior Data Engineer" })).toHaveCount(1);

  await page.getByRole("button", { name: "Vendors" }).click();
  const vendor = page.getByRole("article", { name: "Arjun Staffing" });
  await expect(vendor.getByText(/^Open RTRs: 1 · last RTR /)).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});

test("Ravi compares a C2C rate across bench weeks", async ({ page }) => {
  await page.goto("/network");
  await page.getByRole("button", { name: "Compare pay" }).click();
  const dialog = page.getByRole("dialog", { name: "Compare pay" });
  await dialog.getByLabel("Amount").fill("70");
  await dialog.getByLabel("Pay type").selectOption("c2c");
  await dialog.getByRole("button", { name: "Compare", exact: true }).click();

  await expect(dialog.getByRole("table")).toBeVisible();
  await expect(dialog.getByRole("row")).toHaveCount(4);
  await expect(dialog.getByText(/not tax advice/i).first()).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
});

test("Ravi checks his runway and whether to wait two months for $10/hour more", async ({
  page,
}) => {
  await page.goto("/network");
  await page.getByRole("button", { name: "Take now or wait?" }).click();
  const dialog = page.getByRole("dialog", { name: "Take now or wait?" });
  await dialog.getByLabel("Savings, in $").fill("30000");
  await dialog.getByLabel("Costs a month, in $").fill("5000");
  await dialog
    .getByRole("group", { name: "Offer A" })
    .getByLabel("Pay", { exact: true })
    .fill("65");
  await dialog
    .getByRole("group", { name: "Offer B" })
    .getByLabel("Pay", { exact: true })
    .fill("75");
  await dialog.getByRole("button", { name: "Compare", exact: true }).click();

  await expect(dialog.getByText(/you have 6 months/)).toBeVisible();
  await expect(dialog.getByRole("region", { name: "Offer B" })).toContainText("$20,000 left");
  await expect(dialog.getByText(/Offer B draws level by month/)).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
});

test("F3.1: on a 390x844 phone the first vendor starts within 250 px of the top", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/network");
  await page.getByRole("button", { name: "Add a vendor" }).click();
  const form = page.getByRole("form", { name: "Add a vendor" });
  await form.getByLabel("Name").fill("Arjun Staffing");
  await form.getByRole("button", { name: "Save vendor" }).click();
  const row = page.getByRole("article", { name: "Arjun Staffing" });
  await expect(row).toBeVisible();
  // Measured from the top of the screen, shell bar included (research/10).
  expect((await row.boundingBox())!.y).toBeLessThanOrEqual(250);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  for (const tab of ["Vendors", "RTR"]) {
    // A thumb taps these often: 44 px (WCAG 2.5.5).
    const box = await page.getByRole("button", { name: tab, exact: true }).boundingBox();
    expect(box!.height).toBeGreaterThanOrEqual(44);
  }
});
