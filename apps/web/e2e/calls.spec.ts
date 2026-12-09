import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

// The mock API keeps data in the page's memory, so this test moves inside the app (links and
// Back) and never reloads the page after the first visit.
test("Ravi logs two calls with a vendor rep and the briefing warns him the rate changed", async ({
  page,
}) => {
  await page.goto("/network/contacts");
  await page.getByRole("button", { name: "Add a contact" }).click();
  const person = page.getByRole("form", { name: "New contact" });
  await person.getByLabel("Name").fill("Priya Raman");
  await person.getByLabel("Who they are").selectOption("vendor_rep");
  await person.getByRole("button", { name: "Save contact" }).click();

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  await page.getByRole("button", { name: "Save Senior Data Engineer" }).click();
  while (!page.url().endsWith("/network/contacts")) await page.goBack();

  await page.getByRole("link", { name: "Priya Raman" }).click();
  const linked = page.getByRole("region", { name: "Applications with Priya Raman" });
  await linked
    .getByLabel("Application")
    .selectOption({ label: "Senior Data Engineer · Acme Analytics" });
  await linked.getByRole("button", { name: "Link" }).click();
  await expect(linked.getByRole("link", { name: "Senior Data Engineer" })).toBeVisible();

  const brief = page.getByRole("region", { name: "Before you call Priya Raman" });
  await expect(brief.getByText("Nothing told yet.")).toBeVisible();
  await page.getByRole("button", { name: "Log a call" }).click();
  let call = page.getByRole("form", { name: "New call" });
  await call.getByLabel("When").fill("2026-12-01T10:00");
  await call.getByLabel("Senior Data Engineer").check();
  await call.getByLabel("Rate I quoted").fill("$65/hr C2C");
  await call.getByLabel("RTR given").selectOption("yes");
  await call.getByRole("button", { name: "Add a promise" }).click();
  await call.getByLabel("What was promised").fill("Send the RTR form");
  await expectNoSeriousAccessibilityProblems(page);
  await call.getByRole("button", { name: "Save call" }).dblclick();

  await expect(brief.getByText("$65/hr C2C")).toBeVisible();
  await expect(brief.getByText("Them: Send the RTR form")).toBeVisible();
  // A double click on Save logs one call.
  await expect(
    page
      .getByRole("region", { name: "Calls with Priya Raman" })
      .getByRole("button", { name: /^Delete the call of/ }),
  ).toHaveCount(1);
  await expectNoSeriousAccessibilityProblems(page);

  await brief.getByRole("button", { name: "Done: Send the RTR form" }).click();
  await expect(brief.getByText("No open promises.")).toBeVisible();

  await page.getByRole("button", { name: "Log a call" }).click();
  call = page.getByRole("form", { name: "New call" });
  await call.getByLabel("When").fill("2026-12-08T10:00");
  await call.getByLabel("Rate I quoted").fill("$70/hr C2C");
  await call.getByRole("button", { name: "Save call" }).click();
  await expect(
    brief.getByText(
      "Before that you told them $65/hr C2C. Say the same, or explain why it changed.",
    ),
  ).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
