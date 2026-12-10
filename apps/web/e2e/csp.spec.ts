import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { skipWelcome } from "./welcome";

// FastAPI serves the real build here (e2e/served-api.sh), so the browser enforces the real
// Content-Security-Policy header, Trusted Types included, against a real API and a fresh database.
const screens = [
  { path: "/", heading: "Today" },
  { path: "/jobs", heading: "Jobs" },
  { path: "/saved-searches", heading: "Saved searches" },
  { path: "/applications", heading: "Applications" },
  { path: "/me", heading: "Me" },
  { path: "/settings", heading: "Settings" },
  { path: "/autopilot", heading: "Autopilot" },
  { path: "/more", heading: "More" },
  { path: "/no-such-page", heading: "Page not found" },
  { path: "/terms", heading: "Terms" },
];
// The dev mailer writes one file per email here; file names sort by time.
const outbox = join(import.meta.dirname, "../../api/.outbox");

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

function outboxFiles(): Set<string> {
  try {
    return new Set(readdirSync(outbox));
  } catch {
    return new Set();
  }
}

/** The sign-in link in the newest email to `email` that was not in the outbox before. */
function newLinkFor(email: string, before: Set<string>): string | undefined {
  const fresh = [...outboxFiles()].filter((name) => !before.has(name)).sort();
  for (const name of fresh.reverse()) {
    const text = readFileSync(join(outbox, name), "utf8");
    const link = text.match(/^https?:\/\/\S+#token=\S+$/m)?.[0];
    if (text.startsWith(`To: ${email}\n`) && link) return link;
  }
  return undefined;
}

test("signs in, accepts the terms, and every screen runs under the CSP with no violations", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("console", (message) => {
    // A signed-out page asks /me first and gets the expected 401.
    if (message.type() === "error" && !message.text().includes("401")) errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  await recordViolations(page);
  await skipWelcome(page);

  const response = await page.goto("/sign-in");
  const csp = response?.headers()["content-security-policy"] ?? "";
  expect(csp).toContain("script-src 'self' 'sha256-");
  expect(csp).toContain("require-trusted-types-for 'script'");

  // Sign in through the link the dev mailer wrote.
  const before = outboxFiles();
  await page.getByLabel("Email").fill("ravi@example.com");
  await page.getByRole("button", { name: "Email me a sign-in link" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
  expect(await violationsOnPage(page)).toEqual([]);
  let link: string | undefined;
  await expect.poll(() => (link = newLinkFor("ravi@example.com", before))).toBeTruthy();
  await page.goto(link ?? "");

  // A new person answers the sign-up questions first; the real API refuses everything else until then.
  await expect(page.getByRole("heading", { level: 1, name: "Before you start" })).toBeVisible();
  expect(await violationsOnPage(page)).toEqual([]);
  await page.getByRole("checkbox", { name: "I am 18 or older" }).check();
  await page.getByRole("checkbox", { name: "I accept the Terms and the Privacy notice" }).check();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();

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
  await page
    .getByRole("group", { name: "Quick filters" })
    .getByRole("button", { name: "C2C" })
    .click();
  await expect(page).toHaveURL("/jobs?tax_terms=c2c");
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
