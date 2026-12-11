import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi searches, filters C2C and opens a job beside the list", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/jobs");
  await expect(page.getByText("About 4 jobs")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("searchbox", { name: "Search jobs" }).fill("engineer");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page).toHaveURL("/jobs?q=engineer");
  await expect(page.getByText("About 1 job")).toBeVisible();

  await page.getByRole("searchbox", { name: "Search jobs" }).fill("");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page).toHaveURL("/jobs"); // the cleared search lands before the next click
  await page
    .getByRole("group", { name: "Quick filters" })
    .getByRole("button", { name: "C2C" })
    .click();
  await expect(page).toHaveURL("/jobs?tax_terms=c2c");
  await expect(page.getByText("About 2 jobs")).toBeVisible();

  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  const title = page.getByRole("heading", { level: 2, name: "Senior Data Engineer" });
  await expect(title).toBeFocused();
  await expect(page.getByRole("region", { name: "Contract facts" })).toContainText(
    "From the posting: “C2C or W2”",
  );
  await expect(page.getByRole("link", { name: "Apply on the employer's site" })).toHaveAttribute(
    "target",
    "_blank",
  );
  await expectNoSeriousAccessibilityProblems(page);

  await page.keyboard.press("Escape"); // the open job slides away, the full list is back
  await page.getByRole("button", { name: "Cards" }).click();
  await expect(page.getByRole("article").first()).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  // A card's Details opens the same pane beside the narrow list.
  await page.getByRole("link", { name: "Details for Senior Data Engineer" }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Senior Data Engineer" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});

test("Ravi sees the warnings on a staffing-agency job and can still open and apply", async ({
  page,
}) => {
  await page.goto("/jobs");
  const row = page.getByRole("list", { name: "Jobs" }).getByRole("link", {
    name: /Java Backend Developer/,
  });
  await expect(row).toContainText("Lakeside Talent Partners · Staffing agency");
  await expect(row.getByRole("list", { name: "Warnings" })).toContainText(
    "Be careful: Asks for a fee",
  );

  await row.click();
  const warnings = page.getByRole("region", { name: "Before you apply" });
  await expect(warnings).toContainText(
    "From the posting: “A $200 onboarding fee is due before you start.”",
  );
  await page.getByRole("tab", { name: "Requirements" }).click();
  const workAuth = page.getByRole("region", { name: "Work authorization" });
  await expect(workAuth).toContainText("US citizens or green card holders");
  await expect(workAuth).toContainText("Not legal advice.");
  await expect(page.getByRole("link", { name: "Apply on the employer's site" })).toBeVisible();
  await expect(page.locator("body")).not.toContainText(/fraud|scam/i);
  await expectNoSeriousAccessibilityProblems(page);

  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Cards" }).click();
  const card = page.getByRole("article", { name: "Java Backend Developer" });
  await expect(card.getByRole("list", { name: "Warnings" })).toContainText(
    "Check: Wants to talk only on a chat app",
  );
  await expect(card.getByRole("link", { name: "Apply to Java Backend Developer" })).toHaveAttribute(
    "rel",
    "noopener noreferrer nofollow",
  );
  await expectNoSeriousAccessibilityProblems(page);
});

test("F3.1: on a 390x844 phone the first job starts within 250 px of the top", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/jobs");
  const card = page.locator("[data-job-card]").first();
  await expect(card).toBeVisible();
  const cardTop = (await card.boundingBox())!.y;
  const mainTop = (await page.locator("main").boundingBox())!.y;
  // The shell's top bar is 56 px on a phone; everything below it is this page's to keep short.
  expect(cardTop - mainTop).toBeLessThanOrEqual(250 - 56);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});
