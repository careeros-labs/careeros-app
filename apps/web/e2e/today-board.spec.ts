import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(async ({ page }) => {
  await skipWelcome(page);
  await page.addInitScript(() => localStorage.setItem("careeros.mock.pipeline", "1"));
});

for (const [name, width, height] of [
  ["1440", 1440, 900],
  ["390", 390, 844],
] as const) {
  test(`Today at ${name}: brief, numbers and the pipeline board, with no sideways page scroll`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    const brief = page.getByRole("region", {
      name: /Start with these 3\. \d+ applications? waits? on you below\./,
    });
    await expect(brief).toContainText("Nothing is sent without your click.");
    await expect(brief.getByRole("listitem")).toHaveCount(3);
    await expect(page.getByRole("list", { name: "Numbers" })).toContainText("Fairly sure");
    for (const column of ["Saved", "Applied", "Screening", "Interview", "Offer"]) {
      await expect(page.getByRole("region", { name: column, exact: true })).toBeAttached();
    }
    await page.getByRole("button", { name: /^Stale/ }).click();
    await expect(page.getByText("Stale 9d")).toBeVisible();
    await expect(page.getByRole("region", { name: "Recruiter messages to check" })).toBeVisible();
    // The board scrolls inside its own box; the page itself never scrolls sideways.
    const wide = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(wide).toBe(false);
    if (width < 500) {
      // The brief starts right under the 56 px bar.
      const top = await brief.evaluate((el) => el.getBoundingClientRect().top);
      expect(top).toBeLessThan(250);
    }
    await expectNoSeriousAccessibilityProblems(page);
  });
}

test("Today with no applications shows one slim pipeline line and one recruiter-mail row", async ({
  page,
}) => {
  await page.addInitScript(() => {
    localStorage.removeItem("careeros.mock.pipeline");
    localStorage.setItem("careeros.mock.mail", "1");
  });
  await page.goto("/");
  await expect(
    page.getByText("No applications yet. Save a job or track one from a recruiter mail."),
  ).toBeVisible();
  await expect(page.getByRole("region", { name: "Saved", exact: true })).toHaveCount(0);
  await expect(page.getByText("2 recruiter messages", { exact: true })).toBeVisible();
  await expect(
    page
      .getByRole("region", { name: "Recruiter messages without an application" })
      .locator("xpath=ancestor::li")
      .getByRole("link", { name: "Open Inbox" }),
  ).toHaveAttribute("href", "/inbox");
});
