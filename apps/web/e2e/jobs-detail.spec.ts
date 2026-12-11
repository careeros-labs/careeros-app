import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

// The owner's one detail pattern on Jobs (design v6): the list slides narrow, the job fills the
// right; a phone shows the job full screen with Back. Fictional mock jobs only.
test.beforeEach(({ page }) => skipWelcome(page));

const noSidewaysScroll = () =>
  document.documentElement.scrollWidth <= document.documentElement.clientWidth;

test("Jobs at 1440: the list slides narrow beside the job; Pass moves on with Undo", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/jobs");
  const list = page.getByRole("list", { name: "Jobs" });
  const first = list.getByRole("link").first();
  await first.click();
  const pane = page.getByRole("region", { name: "Job details" });
  await expect(pane.getByRole("heading", { level: 2 })).toBeVisible();
  await expect(page).toHaveURL(/open=/);
  const width = (await list.boundingBox())?.width ?? 0;
  expect(width).toBeGreaterThanOrEqual(340);
  expect(width).toBeLessThanOrEqual(380);
  await expect(pane.getByRole("tab")).toHaveText([
    "Overview",
    "Requirements",
    "Vendor",
    "Description",
  ]);
  await expect(pane.getByRole("list", { name: "Verdict" })).toBeVisible();
  expect(await page.evaluate(noSidewaysScroll)).toBe(true);
  await expectNoSeriousAccessibilityProblems(page);
  await page.screenshot({ path: "test-results/jobs-detail-1440.png" });

  const before = page.url();
  await pane.getByRole("button", { name: /^Pass / }).click();
  await expect(page).not.toHaveURL(before);
  await page.getByRole("button", { name: /^Undo/ }).click();
  await expect(page).toHaveURL(before);
  await page.keyboard.press("Escape");
  await expect(pane).toHaveCount(0);
});

test("Jobs at 390: the job is full screen with Back, controls are 44 px", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/jobs");
  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  const pane = page.getByRole("region", { name: "Job details" });
  await expect(pane.getByRole("heading", { level: 2 })).toBeVisible();
  await expect(page.getByRole("list", { name: "Jobs" })).toHaveCount(0);
  const back = pane.getByRole("link", { name: "Back to jobs" });
  for (const control of [back, pane.getByRole("button", { name: "Next job" })]) {
    expect((await control.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44);
  }
  // Every tab name is whole on a phone: the row wraps instead of hiding the last one.
  for (const tab of await pane.getByRole("tab").all()) {
    const box = await tab.boundingBox();
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(390);
  }
  expect(await page.evaluate(noSidewaysScroll)).toBe(true);
  await expectNoSeriousAccessibilityProblems(page);
  await page.screenshot({ path: "test-results/jobs-detail-390.png" });
  await back.click();
  await expect(page.getByRole("list", { name: "Jobs" })).toBeVisible();
});

test("Esc and then Cards at once: the job closes and the cards show", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/jobs");
  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  await expect(page.getByRole("region", { name: "Job details" })).toBeVisible();
  // Both in one browser task, as a quick person or a slow machine does.
  await page.evaluate(() => {
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    [...document.querySelectorAll("button")].find((b) => b.textContent === "Cards")?.click();
  });
  await expect(page.getByRole("article").first()).toBeVisible();
  await expect(page).toHaveURL(/view=cards/);
  await expect(page).not.toHaveURL(/open=/);
});

test("Apply, then Yes: the job is in Applications as Applied", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/jobs");
  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  const pane = page.getByRole("region", { name: "Job details" });
  const title = (await pane.getByRole("heading", { level: 2 }).textContent()) ?? "";
  const site = page.waitForEvent("popup");
  await pane.getByRole("link", { name: /^Apply/ }).click();
  await (await site).close();
  const ask = page.getByRole("region", { name: `Did you submit ${title}?` });
  await ask.getByRole("button", { name: "Yes, I submitted it" }).click();
  await expect(ask.getByText(`Marked Applied: ${title}.`)).toBeVisible();
  // In the app, not a reload: the mock keeps saved jobs only in this page's memory.
  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Applications" })
    .click();
  await expect(page.getByRole("link", { name: `Open ${title}` })).toBeVisible();
  await expect(page.getByText("Applied").first()).toBeVisible();
});
