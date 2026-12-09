import { AxeBuilder } from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

// WCAG 2.2 AA rules; a serious or critical problem fails the test, smaller ones only show in the report.
async function expectNoSeriousAccessibilityProblems(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  const serious = results.violations.filter(
    (v) => v.impact === "serious" || v.impact === "critical",
  );
  expect(serious.map((v) => `${v.id} (${v.nodes.length}): ${v.help}`)).toEqual([]);
}

test("opens Today, then Jobs from the sidebar", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();
  // The mock worker answers the health check, so no API server is needed.
  await expect(page.getByText("API is ok (version mock).")).toBeVisible();

  await expect(page).toHaveTitle("Today · CareerOS");
  await expectNoSeriousAccessibilityProblems(page);

  // Collapsed to icons, the links keep their names for screen readers.
  await page.getByRole("button", { name: "Collapse the sidebar" }).click();
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
  await expect(page).toHaveURL("/jobs");
  await expect(page).toHaveTitle("Jobs · CareerOS");
  await expect(page.getByRole("heading", { level: 1, name: "Jobs" })).toBeVisible();
  await expect(page.getByRole("article").first()).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
