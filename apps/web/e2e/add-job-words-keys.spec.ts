import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi pastes a job he found elsewhere and saves it", async ({ page }) => {
  await page.goto("/jobs");
  await page.getByRole("button", { name: "Add a job" }).click();
  const dialog = page.getByRole("dialog", { name: "Add a job" });
  await expect(dialog.getByLabel("Job link")).toBeFocused();

  // A link whose page cannot be read: the dialog asks for the text instead.
  await dialog.getByLabel("Job link").fill("https://jobs.example.com/unreadable/42");
  await dialog.getByRole("button", { name: "Add job" }).click();
  await expect(
    dialog.getByText("We could not read that page. Paste the job text instead."),
  ).toBeVisible();

  await dialog
    .getByLabel(/Job text/)
    .fill("Rust Platform Engineer\n<b>C2C</b> contract, remote.\n<script>alert(1)</script>");
  await dialog.getByRole("button", { name: "Add job" }).click();
  await expect(dialog.getByRole("link", { name: "Open Rust Platform Engineer" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await dialog.getByRole("button", { name: "Save Rust Platform Engineer" }).click();
  await expect(dialog.getByText("Saved")).toBeVisible();
  await dialog.getByRole("link", { name: "Open Rust Platform Engineer" }).click();
  await expect(
    page.getByRole("heading", { level: 2, name: "Rust Platform Engineer" }),
  ).toBeVisible();
  await expect(page.getByText("<script>alert(1)</script>")).toBeVisible();
});

test("Ravi taps C2C on a job and reads what it means", async ({ page }) => {
  await page.goto("/jobs");
  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  const facts = page.getByRole("region", { name: "Contract facts" });
  await facts.getByRole("button", { name: "C2C" }).click();
  const meaning = page.getByText(/^C2C: Corp-to-corp/);
  await expect(meaning).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
  await page.keyboard.press("Escape");
  await expect(meaning).toBeHidden();
});

test("Ravi moves through the jobs with J and K and opens one with Enter", async ({ page }) => {
  await page.goto("/jobs");
  const rows = page.getByRole("list", { name: "Jobs" }).getByRole("link");
  await expect(rows.first()).toBeVisible();

  await page.keyboard.press("j");
  await expect(rows.nth(0)).toBeFocused();
  await page.keyboard.press("j");
  await expect(rows.nth(1)).toBeFocused();
  await page.keyboard.press("k");
  await expect(rows.nth(0)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 2, name: "Senior Data Engineer" })).toBeFocused();
  await expectNoSeriousAccessibilityProblems(page);

  // From the opened job, J goes on from the chosen row; keys typed in the search box stay text.
  await page.keyboard.press("j");
  await expect(rows.nth(1)).toBeFocused();
  await page.getByRole("searchbox", { name: "Search jobs" }).fill("");
  await page.getByRole("searchbox", { name: "Search jobs" }).pressSequentially("jk");
  await expect(page.getByRole("searchbox", { name: "Search jobs" })).toHaveValue("jk");
});
