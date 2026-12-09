import { expect, test, type Page } from "@playwright/test";

// FastAPI serves the real build here, so the browser enforces the real Content-Security-Policy header,
// Trusted Types included. Job detail and the sign-in pages are not on main yet; add them here when they land.
const screens = [
  { path: "/", heading: "Today" },
  { path: "/jobs", heading: "Jobs" },
  { path: "/me", heading: "Me" },
  { path: "/settings", heading: "Settings" },
  { path: "/more", heading: "More" },
  { path: "/no-such-page", heading: "Page not found" },
];

// Runs before any page script, outside the page's CSP, and records every blocked script, style or DOM write.
function recordViolations(page: Page) {
  return page.addInitScript(() => {
    const seen: string[] = [];
    Object.assign(window, { cspViolations: seen });
    document.addEventListener("securitypolicyviolation", (event) => {
      seen.push(`${event.violatedDirective}: ${event.blockedURI}`);
    });
  });
}

// The browser reports a violation a moment after it happens, so wait a little before reading the list.
async function violationsOnPage(page: Page): Promise<string[]> {
  return page.evaluate(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
    return (window as unknown as { cspViolations: string[] }).cspViolations;
  });
}

test("every screen runs under the CSP and Trusted Types with no violations", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  await recordViolations(page);

  const response = await page.goto("/");
  const csp = response?.headers()["content-security-policy"] ?? "";
  expect(csp).toContain("script-src 'self' 'sha256-");
  expect(csp).toContain("require-trusted-types-for 'script'");
  // The real API answers through connect-src 'self'.
  await expect(page.getByText("API is ok (version 0.1.0).")).toBeVisible();

  for (const screen of screens) {
    // A fresh load each time: every path gets index.html with the CSP, not only the first one.
    await page.goto(screen.path);
    await expect(page.getByRole("heading", { level: 1, name: screen.heading })).toBeVisible();
    expect(await violationsOnPage(page), screen.path).toEqual([]);
  }

  // Moving around inside the app (no reload) and using a filter chip.
  await page.goto("/");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Jobs" })).toBeVisible();
  await page.getByLabel("Contract type").getByRole("button").first().click();
  expect(await violationsOnPage(page)).toEqual([]);
  expect(errors).toEqual([]);

  // Proof that the checks above can fail: Trusted Types refuses a raw HTML write, and it is recorded.
  const refused = await page.evaluate(() => {
    try {
      document.body.insertAdjacentHTML("beforeend", "<b>raw</b>");
      return false;
    } catch {
      return true;
    }
  });
  expect(refused).toBe(true);
  expect(await violationsOnPage(page)).toEqual([
    expect.stringContaining("require-trusted-types-for"),
  ]);
});
