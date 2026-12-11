import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi sets a C2C floor of $65/hr and Jobs then shows why each job fits", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/me");
  await page.getByRole("textbox", { name: "C2C lowest pay" }).fill("65");
  await page.getByRole("combobox", { name: "C2C pay per" }).selectOption("hour");
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByText("Saved. Jobs now show how well they fit you.")).toBeVisible();
  await page
    .getByLabel("Your LinkedIn About and Experience text")
    .fill("Example Health\nAnalyst\nMar 2017 - May 2018");
  await page.getByRole("button", { name: "Check", exact: true }).click();
  await expect(page.getByRole("list", { name: "Differences" })).toContainText("Example Health");
  await expect(page.getByRole("link", { name: "Download as JSON Resume" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
  const first = page.getByRole("list", { name: "Jobs" }).getByRole("link").first();
  await expect(first).toContainText("86 · Excellent");
  await first.click();

  // The C2C-only job also shows the rule-of-thumb W2 estimate and the floor check.
  const contract = page.getByRole("link", { name: /Python Developer/ });
  await expect(contract).toContainText("≈ $56–61/hr W2 (rule of thumb) · Meets your $65 C2C floor");

  const why = page.getByRole("region", { name: "Why this job: 86 · Excellent" });
  await expect(why).toContainText("Matches: Pay from $70/hour meets your C2C floor of $65/hour.");
  await expectNoSeriousAccessibilityProblems(page);

  await contract.click();
  const facts = page.getByRole("region", { name: "Contract facts" });
  await facts.getByText("How we estimate").click();
  await expect(facts).toContainText("$70/hr C2C ≈ $56–61/hr W2");
  await expect(facts).toContainText("not tax advice");
  await expectNoSeriousAccessibilityProblems(page);
});

test("Ravi saves his work status and his contact details, each with its consent", async ({
  page,
}) => {
  await page.goto("/me");
  await page.getByRole("checkbox", { name: /may keep my work status/ }).check();
  await page.getByRole("combobox", { name: "Your work status" }).selectOption("green_card");
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByText("Saved. Jobs now show how well they fit you.")).toBeVisible();

  const contact = page.getByRole("region", { name: "Contact" });
  await contact.getByRole("textbox", { name: "First name" }).fill("Ravi");
  await contact.getByRole("textbox", { name: "Last name" }).fill("Kumar");
  await contact.getByRole("textbox", { name: "Phone" }).fill("+1 512 555 0100");
  await contact.getByRole("textbox", { name: "LinkedIn URL" }).fill("https://example.com/ravi");
  await contact.getByRole("button", { name: "Save contact details" }).click();
  await expect(contact.getByText("Use your linkedin.com link", { exact: false })).toBeVisible();
  await expect(
    contact.getByText("Tick this box to store your phone", { exact: false }),
  ).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await contact
    .getByRole("textbox", { name: "LinkedIn URL" })
    .fill("https://www.linkedin.com/in/ravi-example");
  await contact.getByRole("checkbox", { name: /Store my phone number/ }).check();
  await contact.getByRole("button", { name: "Save contact details" }).click();
  await expect(
    contact.getByText("Saved. The extension will use these on job forms."),
  ).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
