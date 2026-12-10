import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi saves a search, opens it, turns its alert off and deletes it", async ({ page }) => {
  await page.goto("/jobs?tax_terms=c2c");
  await page.getByRole("button", { name: "Save this search" }).click();
  await expect(page.getByRole("textbox", { name: "Name" })).toHaveValue("C2C");
  await page.getByRole("checkbox", { name: "Email me new jobs that match" }).check();
  await expectNoSeriousAccessibilityProblems(page);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await page.getByRole("link", { name: "See your saved searches" }).click();

  // The mock keeps saved searches in page memory, so the rest moves by links, never a reload.
  await expect(page).toHaveURL("/saved-searches");
  await expect(page.getByRole("heading", { level: 1, name: "Saved searches" })).toBeVisible();
  const search = page.getByRole("listitem", { name: "C2C" });
  const alert = search.getByRole("switch", { name: "Email alerts C2C" });
  await expect(alert).toHaveAttribute("aria-checked", "true");
  await expectNoSeriousAccessibilityProblems(page);

  await search.getByRole("link", { name: "Open C2C" }).click();
  await expect(page).toHaveURL("/jobs?tax_terms=c2c");
  await expect(page.getByText("About 2 jobs")).toBeVisible();
  // Saved searches now sits under Jobs: a link on the Jobs page, not in the main nav.
  await page.getByRole("link", { name: "Saved searches", exact: true }).click();

  await alert.click();
  await expect(alert).toHaveAttribute("aria-checked", "false");

  await search.getByRole("button", { name: "Delete C2C" }).click();
  await expectNoSeriousAccessibilityProblems(page);
  await page.getByRole("button", { name: "Yes, delete" }).click();
  await expect(
    page.getByText("Save a search on the Jobs page to get new matches by email."),
  ).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});

test("the unsubscribe link sends nothing on load and stops alerts on the click", async ({
  page,
}) => {
  const posts: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/notifications/unsubscribe")) posts.push(request.method());
  });
  await page.goto("/unsubscribe#token=a-fictional-unsubscribe-token");

  const stop = page.getByRole("button", { name: "Stop all alert emails" });
  await expect(stop).toBeVisible();
  await expect(page).toHaveURL("/unsubscribe");
  await expectNoSeriousAccessibilityProblems(page);
  expect(posts).toEqual([]);

  await stop.click();
  await expect(page.getByRole("status")).toContainText(
    "Done. Alerts are off. You can turn them on again in Saved searches.",
  );
  expect(posts).toEqual(["POST"]);
  await expectNoSeriousAccessibilityProblems(page);

  // Back from Saved searches: the token is gone from the history, so nothing is sent again.
  await page.getByRole("link", { name: "Saved searches" }).first().click();
  await expect(page).toHaveURL("/saved-searches");
  await page.goBack();
  await expect(page.getByText(/This link is not complete/)).toBeVisible();
  expect(posts).toEqual(["POST"]);
});
