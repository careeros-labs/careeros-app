import { type Page, expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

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
  await expect(page.getByText("Step 1 of 7")).toBeVisible();
  await checkPage(page);
  // The work-status step: skip it with "Prefer not to say".
  await page.getByRole("button", { name: /I look for contracts/ }).click();
  await expect(page.getByText("Step 2 of 7")).toBeVisible();
  // CO-PRIV-06: the opt-in comes first; the question waits for a yes.
  await expect(page.getByRole("checkbox", { name: /may keep my work status/ })).not.toBeChecked();
  await expect(page.getByRole("combobox", { name: "Your work status" })).toHaveCount(0);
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

  await page.goto("/welcome?step=5");
  await expect(page.getByText("Step 5 of 7")).toBeVisible();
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

  // The job sources table is wider than a phone, so its scroll box must be reachable by keyboard.
  await page.goto("/settings");
  await page.getByRole("region", { name: "Job sources" }).getByText("Show every board").click();
  await expect(page.getByRole("row", { name: /Example Bank/ })).toBeVisible();
  await checkPage(page);
});

// The phone has no sidebar, so the More page is where the user menu lives.
test("Sign out opens from the More page", async ({ page }) => {
  await skipWelcome(page);
  await page.goto("/more");
  await page.getByRole("main").getByRole("button", { name: "Ravi" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
});

// A table box is a Tab stop exactly when its table is wider than the box (ScrollBox).
async function expectTabStopsOnlyWhereTablesScroll(page: Page) {
  await expect
    .poll(() =>
      page
        .locator("section.overflow-x-auto")
        .evaluateAll((boxes) =>
          boxes.map((box) => box.scrollWidth > box.clientWidth === box.hasAttribute("tabindex")),
        ),
    )
    .not.toContain(false);
}

test("table boxes scroll by keyboard only when they need to", async ({ page }) => {
  await skipWelcome(page);
  await page.goto("/autopilot?days=90");
  await expect(page.getByRole("region", { name: "Your effort by channel" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Your records by career path" })).toBeVisible();
  await expectTabStopsOnlyWhereTablesScroll(page);
  await checkPage(page);

  await page.goto("/settings");
  await page.getByRole("region", { name: "Job sources" }).getByText("Show every board").click();
  await expect(page.getByRole("region", { name: "Every board" })).toBeVisible();
  await expectTabStopsOnlyWhereTablesScroll(page);
  await checkPage(page);
});

test("Money: the rate lens comes first on a phone, and its tabs are 44 px", async ({ page }) => {
  await skipWelcome(page);
  await page.goto("/money");
  const lens = page.getByRole("region", { name: "Your pay floors, three ways" });
  await expect(lens).toBeVisible();
  // Money's own part: title, purpose line and gaps above the lens stay within 110 px (108 today).
  const main = await page.getByRole("main").boundingBox();
  expect(((await lens.boundingBox())?.y ?? Infinity) - (main?.y ?? 0)).toBeLessThanOrEqual(110);
  for (const name of ["Offers", "Contracts", "Invoices", "Submit card"]) {
    const tab = await page.getByRole("button", { name, exact: true }).boundingBox();
    expect(tab?.height ?? 0, name).toBeGreaterThanOrEqual(44);
  }
  await checkPage(page);
});

// F3.1: the first job mail within 250 px of the top on a 390 px phone (at most 194 px below the
// bar, no sideways scroll), and the kind chips 44 px tall.
test("Inbox: the first job mail starts within 250 px on a phone", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("careeros.mock.mail", "1"));
  await skipWelcome(page);
  await page.goto("/inbox");
  const first = page.getByRole("region", { name: "Vendor requirements" }).getByRole("listitem");
  await expect(first.first()).toBeVisible();
  if ((page.viewportSize()?.width ?? 0) < 768) {
    const top = (await first.first().boundingBox())?.y ?? Infinity;
    const bar = await page.getByRole("banner").boundingBox();
    expect(top).toBeLessThan(250);
    expect(top - ((bar?.y ?? 0) + (bar?.height ?? 0))).toBeLessThanOrEqual(194);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  }
  for (const chip of await page.getByRole("group", { name: "Show" }).getByRole("button").all()) {
    expect((await chip.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44);
  }
  await checkPage(page);
});

test("Inbox: on a phone the mail opens over the list, and Back returns to it", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) >= 768, "phone only");
  await page.addInitScript(() => localStorage.setItem("careeros.mock.mail", "1"));
  await skipWelcome(page);
  await page.goto("/inbox");
  await page.getByRole("link", { name: "C2C Sr Data Engineer, Charlotte NC" }).click();
  await expect(page.getByRole("region", { name: "Open mail" })).toBeVisible();
  await expect(page.locator("[data-list-item]").first()).toBeHidden();
  const back = page.getByRole("link", { name: "Back to the list" });
  expect((await back.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44);
  for (const name of ["Done", "Track"]) {
    const control = page.getByRole(name === "Done" ? "button" : "link", { name, exact: true });
    expect((await control.boundingBox())?.height ?? 0, name).toBeGreaterThanOrEqual(44);
  }
  await checkPage(page);
  await page.screenshot({ path: "test-results/inbox-reading-390.png" });
  await back.click();
  await expect(page.locator("[data-list-item]").first()).toBeVisible();
  await page.screenshot({ path: "test-results/inbox-390.png" });
});

// F3.1: the first useful thing within 250 px of the top on a 390 px phone (same shape as Jobs):
// at most 194 px below the 56 px bar, and no sideways scroll.
test("Money: the rate lens starts within 250 px of the top on a phone", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) >= 768, "phone only");
  await skipWelcome(page);
  await page.goto("/money");
  const lens = page.getByRole("region", { name: "Your pay floors, three ways" });
  await expect(lens).toBeVisible();
  const top = (await lens.boundingBox())?.y ?? Infinity;
  const bar = await page.getByRole("banner").boundingBox();
  expect(top).toBeLessThan(250);
  expect(top - ((bar?.y ?? 0) + (bar?.height ?? 0))).toBeLessThanOrEqual(194);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test("Today puts its Monday brief within 250 px of the top on a phone", async ({ page }) => {
  await skipWelcome(page);
  await page.goto("/");
  const line = page.getByRole("region", { name: /needs? you/ });
  await expect(line).toBeVisible();
  const box = await line.boundingBox();
  const phone = (page.viewportSize()?.width ?? 0) < 768;
  if (phone) expect(box?.y ?? 999).toBeLessThan(250);
  await checkPage(page);
});
