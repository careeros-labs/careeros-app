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
  await page.getByRole("group", { name: "Contract" }).getByRole("button", { name: "C2C" }).click();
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

  await page.getByRole("button", { name: "Cards" }).click();
  await expect(page.getByRole("article").first()).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  // A card's Details opens the job as its own page.
  await page.getByRole("link", { name: "Details for Senior Data Engineer" }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Senior Data Engineer" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
