import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

// The mock API keeps data in the page's memory, so this test moves inside the app (links and
// Back) and never reloads the page after the first visit.
test("Ravi adds a vendor rep, links her to an application and copies his bench card", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/network/contacts");
  await expect(page.getByText(/No contacts yet/)).toBeVisible();
  await expect(page.getByRole("link", { name: "Set up your profile" })).toBeVisible();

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

  // A saved job and a profile, made on their own pages, then Back to Contacts.
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  await page.getByRole("button", { name: "Save Senior Data Engineer" }).click();
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Me" }).click();
  await page.getByRole("textbox", { name: "C2C lowest pay" }).fill("65");
  await page.getByRole("combobox", { name: "C2C pay per" }).selectOption("hour");
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByText("Saved. Jobs now show how well they fit you.")).toBeVisible();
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

  await page.getByRole("link", { name: "Back to contacts" }).first().click();
  const card = page.getByRole("region", { name: "Your bench card" });
  await card.getByLabel("Available from").fill("2 weeks notice");
  await expect(card.getByLabel("Card to copy")).toHaveValue(/Rate: \$65\/hr C2C/);
  await expect(card.getByLabel("Card to copy")).toHaveValue(/Available: 2 weeks notice/);
  await card.getByRole("button", { name: "Copy" }).click();
  await expect(card.getByText("Copied. CareerOS never sends it.")).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain("2 weeks notice");
  await expectNoSeriousAccessibilityProblems(page);
});
