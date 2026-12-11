import { type Page, expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

// The offer-stage application of the fictional pipeline.
const OFFER_APP = "0193b0a0-0000-7000-8000-00000000c010";

test.beforeEach(async ({ page }) => {
  await skipWelcome(page);
  await page.addInitScript(() => localStorage.setItem("careeros.mock.pipeline", "1"));
});

async function openOfferTab(page: Page) {
  await page.goto(`/applications?open=${OFFER_APP}`);
  await page.getByRole("tab", { name: "Offer" }).click();
}

async function openContractTab(page: Page) {
  await page.getByRole("tab", { name: "Contract" }).click();
}

test("Ravi adds two offers, compares them, accepts one and undoes it", async ({ page }) => {
  await openOfferTab(page);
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
  await openOfferTab(page);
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

  await openContractTab(page);
  await expect(page.getByRole("heading", { name: "Example Insurer" })).toBeVisible();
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

  const insurance = page.getByRole("region", { name: "Insurance" });
  const need = insurance.getByRole("form", { name: "Add required cover" });
  await need.getByLabel("Kind of insurance").selectOption("general_liability");
  await need.getByLabel("Minimum cover ($)").fill("1000000");
  await need.getByRole("button", { name: "Add requirement" }).click();
  await expect(insurance.getByText("Missing", { exact: true })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  const extend = page.getByRole("form", { name: "Extend the contract" });
  await extend.getByLabel("New end date").fill("2027-12-31");
  await extend.getByRole("button", { name: "Save extension" }).click();
  await expect(page.getByText("Extended")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});

test("Ravi bills a contract and marks the invoice sent", async ({ page }) => {
  await openOfferTab(page);
  await page.getByRole("button", { name: "Add an offer" }).click();
  const offer = page.getByRole("form", { name: "Add an offer" });
  await offer.getByLabel("Vendor", { exact: true }).fill("Arjun Staffing");
  await offer.getByLabel("End client").fill("Example Retailer");
  await offer.getByLabel("Rate").fill("85");
  await offer.getByRole("button", { name: "Save offer" }).click();
  await page
    .getByRole("article", { name: "Example Retailer" })
    .getByRole("button", { name: "Accept" })
    .click();

  await openContractTab(page);
  await page.getByRole("button", { name: "Add an invoice" }).click();
  const form = page.getByRole("form", { name: "Add an invoice" });
  await form.getByLabel("Contract").selectOption({ label: "Example Retailer" });
  await form.getByLabel("Invoice number").fill("INV-100");
  await form.getByLabel("Work from").fill("2027-02-01");
  await form.getByLabel("Work to").fill("2027-02-28");
  await form.getByLabel("Amount ($)").fill("13600");
  await form.getByRole("button", { name: "Save invoice" }).click();
  const invoice = page.getByRole("article", { name: "INV-100 · Example Retailer" });
  await invoice.getByRole("button", { name: "Mark sent" }).click();
  await expect(invoice.getByText("Open", { exact: true })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});

test("Ravi fills in a rate on his profile, then copies his submit card", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/me");
  await page.getByRole("textbox", { name: "C2C lowest pay" }).fill("65");
  await page.getByRole("combobox", { name: "C2C pay per" }).selectOption("hour");
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByText("Saved. Jobs now show how well they fit you.")).toBeVisible();

  await page.getByText("Submit card for vendors").click();
  const card = page.getByRole("region", { name: "Your submit card" });
  await expect(card).not.toContainText("Rate");
  await page.getByRole("checkbox", { name: "Show a rate on this card" }).check();
  await page.getByRole("textbox", { name: "C2C rate (USD per hour)" }).fill("80");
  await expect(card).toContainText("Rate: $80/hr C2C");
  await page.getByRole("button", { name: "Add a W2 estimate" }).click();
  await expect(card).toContainText("/hr W2 (estimate from my C2C rate)");
  await expect(page.getByRole("button", { name: "Copy card" })).toBeEnabled();
  await expect(page.getByRole("button", { name: "Download .txt" })).toBeEnabled();
  await page.getByLabel("Who is this card for? (vendor or recruiter)").fill("Apex Staffing");
  await page.getByRole("button", { name: "Copy card" }).click();
  const shared = page.getByRole("region", { name: "Shared with" });
  await expect(shared).toContainText("Apex Staffing");
  await expect(shared).toContainText("copied");
  await expectNoSeriousAccessibilityProblems(page);
});
