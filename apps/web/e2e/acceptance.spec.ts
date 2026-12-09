import { expect, test, type Page } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

// The mock API starts as a new person who has not accepted the terms yet; records every API call.
async function asNewPerson(page: Page) {
  await skipWelcome(page);
  await page.addInitScript(() => localStorage.setItem("careeros.mock.new-person", "1"));
  const asked: string[] = [];
  page.on("request", (request) => {
    const { pathname } = new URL(request.url());
    if (pathname.startsWith("/api/")) asked.push(pathname);
  });
  return asked;
}

test("a new person answers the 18+ and terms questions before anything else", async ({ page }) => {
  const asked = await asNewPerson(page);
  await page.goto("/");

  const heading = page.getByRole("heading", { level: 1, name: "Before you start" });
  await expect(heading).toBeFocused();
  await expect(page.getByRole("navigation", { name: "Main" })).toHaveCount(0);
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("checkbox", { name: "I am 18 or older" })).toBeFocused();
  await expect(page.getByText("Tick this box if you are 18 or older.")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
  expect(asked.filter((path) => path.startsWith("/api/v1/jobs"))).toEqual([]);

  await page.getByRole("checkbox", { name: "I am 18 or older" }).check();
  await page.getByRole("checkbox", { name: "I accept the Terms and the Privacy notice" }).check();
  await page.getByRole("button", { name: "Continue" }).click();

  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();
  const accepted = asked.indexOf("/api/v1/me/acceptance");
  expect(accepted).toBeGreaterThan(-1);
  // Nothing but /me was asked before the answers were saved.
  expect(asked.slice(0, accepted).filter((path) => path !== "/api/v1/me")).toEqual([]);
});

test("the terms and privacy links open draft pages", async ({ page }) => {
  await asNewPerson(page);
  await page.goto("/");
  const [terms] = await Promise.all([
    page.waitForEvent("popup"),
    page.getByRole("link", { name: "Terms" }).click(),
  ]);
  await expect(terms.getByRole("heading", { level: 1, name: "Terms" })).toBeVisible();
  await expect(terms.getByText("Draft. The final text is coming.")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(terms);

  await page.goto("/privacy");
  await expect(page.getByRole("heading", { level: 1, name: "Privacy notice" })).toBeVisible();
});

test("a person under 18 is stopped and can sign out", async ({ page }) => {
  const asked = await asNewPerson(page);
  await page.goto("/");
  await page.getByRole("button", { name: "I am under 18" }).click();

  await expect(
    page.getByRole("heading", { level: 1, name: "CareerOS is for people 18 or older." }),
  ).toBeFocused();
  await expectNoSeriousAccessibilityProblems(page);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Sign in" })).toBeVisible();
  expect(asked).not.toContain("/api/v1/me/acceptance");
});

test("the sign-in page offers Google when the server has it on", async ({ page }) => {
  await asNewPerson(page);
  await page.addInitScript(() => localStorage.setItem("careeros.mock.google", "1"));
  await page.goto("/");
  await page.getByRole("button", { name: "I am under 18" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();

  const google = page.getByRole("link", { name: "Sign in with Google" });
  await expect(google).toHaveAttribute("href", "/auth/google/start?next=%2F");
  await expect(page.getByRole("button", { name: "Email me a sign-in link" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
