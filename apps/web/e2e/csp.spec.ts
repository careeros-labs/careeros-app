import { expect, test } from "@playwright/test";

// FastAPI serves the real build here, so the browser enforces the real Content-Security-Policy header.
test("the built app runs under the CSP with no violations", async ({ page }) => {
  const violations: string[] = [];
  page.on("console", (message) => {
    if (message.text().includes("Content Security Policy")) violations.push(message.text());
  });

  const response = await page.goto("/");
  expect(response?.headers()["content-security-policy"]).toContain("script-src 'self' 'sha256-");
  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();
  // The real API answers through connect-src 'self'.
  await expect(page.getByText("API is ok (version 0.1.0).")).toBeVisible();

  // A client route on a fresh load gets index.html and the same CSP.
  await page.goto("/jobs");
  await expect(page.getByRole("heading", { level: 1, name: "Jobs" })).toBeVisible();

  expect(violations).toEqual([]);
});
