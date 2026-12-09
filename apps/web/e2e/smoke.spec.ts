import { expect, test } from "@playwright/test";

test("opens Today, then Jobs from the sidebar", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();
  // The mock worker answers the health check, so no API server is needed.
  await expect(page.getByText("API is ok (version mock).")).toBeVisible();

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
  await expect(page).toHaveURL("/jobs");
  await expect(page.getByRole("heading", { level: 1, name: "Jobs" })).toBeVisible();
  await expect(page.getByRole("article").first()).toBeVisible();
});
