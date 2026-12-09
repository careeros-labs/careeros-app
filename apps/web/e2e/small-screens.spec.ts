import { type Page, expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";

// Runs in the phone (390 px) and tablet (820 px) projects of playwright.config.ts.
async function expectNoSidewaysScroll(page: Page) {
  const wider = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
  );
  expect(wider, "the page scrolls sideways").toBe(false);
}

async function checkPage(page: Page) {
  await expectNoSidewaysScroll(page);
  await expectNoSeriousAccessibilityProblems(page);
}

test("the main pages fit a small screen and pass the accessibility check", async ({ page }) => {
  const phone = (page.viewportSize()?.width ?? 0) < 768;

  // A new user lands on the welcome steps first.
  await page.goto("/");
  await expect(page).toHaveURL("/welcome");
  await expect(page.getByText("Step 1 of 6")).toBeVisible();
  await checkPage(page);
  await page.getByRole("link", { name: "Skip for now" }).click();

  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Finish setting up" })).toBeVisible();
  await checkPage(page);

  await page.goto("/jobs");
  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  // Below 1280 px a job opens as its own page.
  await expect(page).toHaveURL(/\/jobs\/[0-9a-f-]+$/);
  await expect(page.getByRole("heading", { level: 2, name: "Senior Data Engineer" })).toBeVisible();
  await expect(page).toHaveTitle("Job details · CareerOS");
  await checkPage(page);
  await page.getByRole("button", { name: "Save Senior Data Engineer" }).click();
  await expect(page.getByRole("link", { name: "Open in Applications" })).toBeVisible();
  await page.getByRole("link", { name: "← All jobs" }).click();
  await expect(page).toHaveURL("/jobs");
  await checkPage(page);

  // Client-side navigation keeps the mock's saved job (a reload would start the mock afresh).
  await page
    .getByRole("link", { name: /Applications/ })
    .first()
    .click();
  await expect(
    page.getByRole("combobox", { name: "Stage for Senior Data Engineer" }),
  ).toBeVisible();
  await checkPage(page);
  await page.getByRole("button", { name: "Board" }).click();
  await expect(page.getByRole("region", { name: "Saved", exact: true })).toBeVisible();
  await checkPage(page);

  await page.goto("/welcome?step=4");
  await expect(page.getByText("Step 4 of 6")).toBeVisible();
  await checkPage(page);

  await page.goto("/autopilot");
  await expect(page.getByText("Not enough data yet (9 of 23)")).toBeVisible();
  await checkPage(page);

  await page.goto("/me");
  await expect(page.getByRole("textbox", { name: "C2C lowest pay" })).toBeVisible();
  await checkPage(page);
  if (phone) {
    const tabs = page.getByRole("navigation", { name: "Tabs" });
    await expect(tabs.getByRole("link", { name: "More" })).toHaveAttribute("aria-current", "page");
  }
});
