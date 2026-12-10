import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

// The owner's one detail pattern (design v6): a click slides the list narrow and the item fills
// the right; a phone shows the detail full screen with Back. Fictional pipeline data only.
test.beforeEach(async ({ page }) => {
  await skipWelcome(page);
  await page.addInitScript(() => localStorage.setItem("careeros.mock.pipeline", "1"));
});

// The slide is 250 ms of opacity and transform; check colours only once it has ended.
const slidIn = async (page: import("@playwright/test").Page) =>
  expect
    .poll(() =>
      page
        .getByRole("region", { name: "Application details" })
        .evaluate((el) => getComputedStyle(el).opacity),
    )
    .toBe("1");

const noSidewaysScroll = () =>
  document.documentElement.scrollWidth <= document.documentElement.clientWidth;

test("Applications at 1440: the list slides narrow beside the detail; J, Esc and Back work", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/applications?view=board");
  await page.getByRole("link", { name: "Open Python ETL Lead" }).click();
  const pane = page.getByRole("region", { name: "Application details" });
  await expect(pane.getByRole("heading", { name: "Python ETL Lead" })).toBeVisible();
  await expect(page).toHaveURL(/open=/);

  const narrow = page.getByRole("list", { name: "Applications" });
  const width = (await narrow.boundingBox())?.width ?? 0;
  expect(width).toBeGreaterThanOrEqual(340);
  expect(width).toBeLessThanOrEqual(380);
  await expect(pane.getByRole("list", { name: "Verdict" })).toBeVisible();
  await expect(pane.getByRole("tab")).toHaveText(["Timeline", "Job", "Vendor", "Notes"]);
  expect(await page.evaluate(noSidewaysScroll)).toBe(true);
  await slidIn(page);
  await expectNoSeriousAccessibilityProblems(page);
  await page.screenshot({ path: "test-results/applications-detail-1440.png" });

  const count = await pane.getByText(/^\d+ of \d+$/).textContent();
  await page.keyboard.press("j");
  await expect(pane.getByText(/^\d+ of \d+$/)).not.toHaveText(count ?? "");
  await page.goBack();
  await expect(pane.getByRole("heading", { name: "Python ETL Lead" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(pane).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Open Python ETL Lead" })).toBeVisible();
});

test("Applications at 390: the detail is full screen with Back, controls are 44 px", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/applications");
  await page.getByRole("link", { name: "Open Python ETL Lead" }).click();
  const pane = page.getByRole("region", { name: "Application details" });
  await expect(pane.getByRole("heading", { name: "Python ETL Lead" })).toBeVisible();
  await expect(page.getByRole("list", { name: "Applications" })).toHaveCount(0);
  const back = pane.getByRole("link", { name: "Back to applications" });
  for (const control of [back, pane.getByRole("button", { name: "Next application" })]) {
    expect((await control.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44);
  }
  expect(await page.evaluate(noSidewaysScroll)).toBe(true);
  await slidIn(page);
  await expectNoSeriousAccessibilityProblems(page);
  await page.screenshot({ path: "test-results/applications-detail-390.png" });
  await back.click();
  await expect(pane).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Open Python ETL Lead" })).toBeVisible();
});
