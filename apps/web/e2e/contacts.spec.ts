import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

// The mock API keeps data in the page's memory, so this test moves inside the app (links and
// Back) and never reloads the page after the first visit.
test("Ravi adds a vendor rep and links her to an application", async ({ page }) => {
  await page.goto("/network/contacts");
  await expect(page.getByText(/No contacts yet/)).toBeVisible();

  await page.getByRole("button", { name: "Add a contact" }).click();
  const form = page.getByRole("form", { name: "New contact" });
  await form.getByLabel("Name").fill("Priya Raman");
  await form.getByLabel("Who they are").selectOption("vendor_rep");
  await form.getByLabel("Company or vendor").fill("Example Staffing");
  await form.getByLabel("LinkedIn URL").fill("https://www.linkedin.com/in/priya-example");
  await expectNoSeriousAccessibilityProblems(page);
  await form.getByRole("button", { name: "Save contact" }).dblclick();
  const table = page.getByRole("table", { name: "Contacts" });
  await expect(table.getByRole("link", { name: "Priya Raman" })).toHaveCount(1);
  await expectNoSeriousAccessibilityProblems(page);

  // A saved job, made on its own page, then Back to Contacts.
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  await page.getByRole("button", { name: "Save Senior Data Engineer" }).click();
  while (!page.url().endsWith("/network/contacts")) await page.goBack();

  await page.getByRole("link", { name: "Priya Raman" }).click();
  await expect(page.getByRole("heading", { name: "Priya Raman" })).toBeVisible();
  await expect(page.getByRole("link", { name: "LinkedIn profile" })).toHaveAttribute(
    "href",
    "https://www.linkedin.com/in/priya-example",
  );
  const linked = page.getByRole("region", { name: "Applications with Priya Raman" });
  await linked
    .getByLabel("Application")
    .selectOption({ label: "Senior Data Engineer · Acme Analytics" });
  await linked.getByRole("button", { name: "Link" }).click();
  await expect(linked.getByRole("link", { name: "Senior Data Engineer" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
