import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

// A fake LinkedIn export, written here; LinkedIn puts note lines above the header.
const CONNECTIONS = [
  "Notes:",
  '"When exporting your connection data, some emails are missing."',
  "",
  "First Name,Last Name,URL,Email Address,Company,Position,Connected On",
  "Priya,Raman,https://www.linkedin.com/in/priya-example,,Example Staffing,Recruiter,12 Mar 2024",
  ",,https://www.linkedin.com/in/nobody,,,,01 Jan 2023",
].join("\n");

test("Ravi imports his LinkedIn connections and records a referral ask", async ({ page }) => {
  await page.goto("/network/contacts");
  await page.getByRole("button", { name: "Import from LinkedIn" }).click();
  const importer = page.getByRole("region", { name: "Import from LinkedIn" });
  await importer.getByLabel("Connections.csv from your LinkedIn export").setInputFiles({
    name: "Connections.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(CONNECTIONS),
  });
  await expect(
    importer.getByText("1 new, 0 already a contact, 1 cannot be imported."),
  ).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
  await importer.getByRole("button", { name: "Import 1 new contact" }).click();
  await expect(importer.getByText("Added 1 contact.")).toBeVisible();

  await page
    .getByRole("table", { name: "Contacts" })
    .getByRole("link", { name: "Priya Raman" })
    .click();
  const referrals = page.getByRole("region", { name: "Referrals with Priya Raman" });
  await referrals.getByRole("button", { name: "Record an ask" }).click();
  const form = referrals.getByRole("form", { name: "New referral ask" });
  await form.getByLabel("Company").fill("Example Bank");
  await form.getByLabel("Asked on").fill("2026-12-01");
  await form.getByLabel("Thank-you reminder").fill("2026-12-05");
  await expectNoSeriousAccessibilityProblems(page);
  await form.getByRole("button", { name: "Save ask" }).click();
  await expect(referrals.getByText("Example Bank · asked 1 Dec 2026")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("link", { name: "Back to contacts" }).first().click();
  const open = page.getByRole("region", { name: "Open referral asks" });
  await expect(open.getByRole("link", { name: "Priya Raman" })).toBeVisible();
  await expect(open.getByText("Thank-you due 5 Dec 2026")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
