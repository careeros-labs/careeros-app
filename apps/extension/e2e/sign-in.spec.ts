import { API, expect, signIn, test } from "./fixtures";
import { JOB_PAGE } from "./ats-pages";
import type { BrowserContext, Page } from "@playwright/test";

test("signs in, refreshes with a new token each time, and signs out", async ({ api, popup }) => {
  await expect(popup.getByRole("button", { name: "Sign in" })).toBeVisible();
  await popup.getByRole("button", { name: "Sign in" }).click();
  await expect(popup.getByText("Signed in as ravi@example.com")).toBeVisible();
  await expect(popup.getByRole("button", { name: "Sign out" })).toBeVisible();

  // Opening the popup again asks the worker, which must refresh before calling /me.
  await popup.reload();
  await expect(popup.getByText("Signed in as ravi@example.com")).toBeVisible();
  expect(api.seen.refreshSent.length).toBeGreaterThanOrEqual(2);
  expect(new Set(api.seen.refreshSent).size).toBe(api.seen.refreshSent.length);

  await popup.getByRole("button", { name: "Sign out" }).click();
  await expect(popup.getByRole("button", { name: "Sign in" })).toBeVisible();
  await expect(popup.getByText("Signed in as")).toHaveCount(0);
  expect(api.seen.revoked).toEqual([api.seen.issued.at(-1)]);
  expect(api.seen.paths).toEqual(
    expect.arrayContaining([
      "GET /oauth/authorize",
      "POST /oauth/token",
      "GET /api/v1/me",
      "POST /oauth/revoke",
    ]),
  );

  // Signed out: opening the popup again makes no request at all.
  const before = api.seen.paths.length;
  await popup.reload();
  await expect(popup.getByRole("button", { name: "Sign in" })).toBeVisible();
  expect(api.seen.paths).toHaveLength(before);
});

// The popup acts on the active tab, so the job page is brought to the front first.
async function signInAndOpenJob(context: BrowserContext, popup: Page) {
  await signIn(popup);
  const page = await context.newPage();
  await page.goto(JOB_PAGE.url);
  await page.bringToFront();
  await popup.getByRole("button", { name: "Save this job" }).click();
}

test("saves the job page to CareerOS after a click", async ({ api, context, popup }) => {
  await signInAndOpenJob(context, popup);
  await expect(popup.getByRole("status")).toContainText("Saved to CareerOS · Open in Applications");
  await expect(popup.getByRole("link", { name: "Open in Applications" })).toHaveAttribute(
    "href",
    `${API}/applications`,
  );
  expect(api.seen.captured).toEqual([
    {
      url: JOB_PAGE.url,
      posting: {
        title: "Data Engineer",
        company: "Example Bank",
        location: "Austin, TX",
        employment_type: "CONTRACTOR",
        date_posted: "2026-12-01",
        apply_url: JOB_PAGE.url,
      },
    },
  ]);
  expect(api.seen.applied).toEqual([{ job_id: "job-1" }]);
});

test("says in plain words when CareerOS refuses the page's address", async ({
  api,
  context,
  popup,
}) => {
  api.next.capture = { status: 422, json: { error: { code: "url_not_allowed", message: "x" } } };
  await signInAndOpenJob(context, popup);
  await expect(popup.getByRole("status")).toContainText("This page's address can't be saved.");
  expect(api.seen.applied).toEqual([]);
});
