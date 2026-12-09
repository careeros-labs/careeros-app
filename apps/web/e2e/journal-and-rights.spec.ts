import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi writes, edits and deletes a private journal entry, with the 988 line in view", async ({
  page,
}) => {
  await page.goto("/me");
  await page.getByRole("link", { name: "Private journal" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Private journal" })).toBeVisible();
  await expect(page.getByText("No entries yet. Write the first one above.")).toBeVisible();
  await expect(page.getByRole("link", { name: "988" })).toHaveAttribute("href", "tel:988");

  await page
    .getByRole("textbox", { name: "Today's entry" })
    .fill("Two vendor calls. <b>Tired</b>.");
  await page.getByRole("button", { name: "Save entry" }).click();
  const entries = page.getByRole("list", { name: "Entries" });
  await expect(entries.getByText("Two vendor calls. <b>Tired</b>.")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await entries.getByRole("button", { name: /^Edit the entry from/ }).click();
  await expect(page.getByRole("textbox", { name: "Edit the entry" })).toBeFocused();
  await page.getByRole("textbox", { name: "Edit the entry" }).fill("Rested now.");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(entries.getByText("Rested now.")).toBeVisible();

  await entries.getByRole("button", { name: /^Delete the entry from/ }).click();
  await expect(page.getByRole("button", { name: "Keep it" })).toBeFocused();
  await expectNoSeriousAccessibilityProblems(page);
  await page.getByRole("button", { name: "Yes, delete" }).click();
  await expect(page.getByText("No entries yet. Write the first one above.")).toBeVisible();
});

test("A job with no pay shows the pay-range reminder and the rights box", async ({ page }) => {
  await page.goto("/jobs");
  await page
    .getByRole("list", { name: "Jobs" })
    .getByRole("link", { name: /Java Backend/ })
    .click();
  const facts = page.getByRole("region", { name: "Contract facts" });
  await expect(facts.getByText("you can ask for it")).toBeVisible();
  await expect(facts.getByText("E-Verify checks that a new hire")).toBeHidden();
  await facts.getByText("Know your rights").click();
  await expect(facts.getByText("E-Verify checks that a new hire")).toBeVisible();
  await expect(facts.getByText("General information, not legal advice.")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
