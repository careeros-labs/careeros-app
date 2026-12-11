import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi adds a note to the timeline once, then moves a quiet application to No reply", async ({
  page,
}) => {
  await page.goto("/jobs");
  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  await page.getByRole("button", { name: "Save Senior Data Engineer" }).click();
  await page.getByRole("link", { name: "Open in Applications" }).click();
  await expect(page.getByText("No follow-ups due.")).toBeVisible();

  await page
    .getByRole("combobox", { name: "Stage for Senior Data Engineer" })
    .selectOption("applied");
  const followUps = page.getByRole("region", { name: "Follow-ups (1)" });
  await expect(followUps.getByText(/Looks like no reply is coming/)).toBeVisible();

  await expect(page).toHaveURL(/\/applications/); // Jobs has its own Table button
  await page.getByRole("button", { name: "Table" }).click(); // rounds, history and bulk live in the table
  await page.getByRole("link", { name: "Open Senior Data Engineer" }).click();
  const panel = page.getByRole("region", { name: "Timeline for Senior Data Engineer" });
  await expect(panel.getByText("Moved from Saved to Applied")).toBeVisible();
  await panel.getByLabel("Note", { exact: true }).fill("Lina will call on Friday.");
  await expectNoSeriousAccessibilityProblems(page);
  await panel.getByRole("button", { name: "Add", exact: true }).dblclick();
  await expect(panel.getByText("Lina will call on Friday.")).toHaveCount(1);
  await expect(panel.getByLabel("Note", { exact: true })).toHaveValue("");

  const proof = panel.getByRole("region", { name: "Proof" });
  await proof.getByRole("button", { name: "Save the posting now" }).click();
  await expect(proof.getByRole("list", { name: "Proof kept" })).toContainText(
    "The posting as it was when you saved it",
  );
  await expectNoSeriousAccessibilityProblems(page);

  // Esc slides the detail away; the follow-ups sit above the full list again.
  await page.keyboard.press("Escape");
  // Nothing moved on its own; the click is the person's choice, and Undo is there.
  await expect(page.getByRole("combobox", { name: "Stage for Senior Data Engineer" })).toHaveValue(
    "applied",
  );
  await followUps.getByRole("button", { name: "Move to No reply: Senior Data Engineer" }).click();
  await expect(page.getByText("Moved to No reply")).toBeVisible();
  await expect(page.getByText("No follow-ups due.")).toBeVisible();

  // No reply is a closed stage, so the application and its timeline are under Closed now.
  await page.getByRole("button", { name: "Closed" }).click();
  await page.getByRole("link", { name: "Open Senior Data Engineer" }).click();
  await expect(panel.getByText("Moved from Applied to No reply")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
