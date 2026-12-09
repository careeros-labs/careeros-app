import { API, expect, signIn, test } from "./fixtures";
import { JOB_PAGE } from "./ats-pages";
import { checkProof } from "../lib/dpop-check";
import type { BrowserContext, Page } from "@playwright/test";

/** Where the worker keeps the sign-in: which stores hold a refresh token, and the DPoP key. */
async function keptSignIn(context: BrowserContext) {
  const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
  return worker.evaluate(async () => {
    // Runs inside the extension's worker, where `chrome` exists; this file has no types for it.
    type Area = { get(key: string): Promise<Record<string, unknown>> };
    type Chrome = { storage: { local: Area; session: Area } };
    const { chrome } = globalThis as unknown as { chrome: Chrome };
    const db = await new Promise<IDBDatabase>((resolve, reject) => {
      const open = indexedDB.open("careeros", 1);
      open.onupgradeneeded = () => open.result.createObjectStore("keys");
      open.onsuccess = () => resolve(open.result);
      open.onerror = () => reject(open.error);
    });
    const keys = await new Promise<CryptoKeyPair | undefined>((resolve) => {
      const read = db.transaction("keys").objectStore("keys").get("dpop");
      read.onsuccess = () => resolve(read.result as CryptoKeyPair | undefined);
    });
    db.close();
    const exported = await crypto.subtle.exportKey("jwk", keys?.privateKey as CryptoKey).then(
      () => "exported",
      () => "refused",
    );
    return {
      local: "refreshToken" in (await chrome.storage.local.get("refreshToken")),
      session: "refreshToken" in (await chrome.storage.session.get("refreshToken")),
      key: keys ? { extractable: keys.privateKey.extractable, exported } : null,
    };
  });
}

test("signs in, refreshes with a new token each time, and signs out", async ({
  api,
  context,
  popup,
}) => {
  await expect(popup.getByRole("button", { name: "Sign in" })).toBeVisible();
  await popup.getByRole("button", { name: "Sign in" }).click();
  await expect(popup.getByText("Signed in as ravi@example.com")).toBeVisible();
  await expect(popup.getByRole("button", { name: "Sign out" })).toBeVisible();
  // The server bound the sign-in to the extension's key, so the refresh token may sit on disk.
  expect(new Set(api.seen.tokenTypes)).toEqual(new Set(["DPoP"]));
  expect(await keptSignIn(context)).toEqual({
    local: true,
    session: false,
    key: { extractable: false, exported: "refused" },
  });

  // Opening the popup again asks the worker, which must refresh before calling /me.
  await popup.reload();
  await expect(popup.getByText("Signed in as ravi@example.com")).toBeVisible();
  expect(api.seen.refreshSent.length).toBeGreaterThanOrEqual(2);
  expect(new Set(api.seen.refreshSent).size).toBe(api.seen.refreshSent.length);

  await popup.getByRole("button", { name: "Sign out" }).click();
  await expect(popup.getByRole("button", { name: "Sign in" })).toBeVisible();
  await expect(popup.getByText("Signed in as")).toHaveCount(0);
  expect(api.seen.revoked).toEqual([api.seen.issued.at(-1)]);
  expect(await keptSignIn(context)).toEqual({ local: false, session: false, key: null });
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
  // The capture carried the DPoP token and a proof signed by the key the sign-in is bound to.
  const [sent] = api.seen.captureHeaders;
  const token = sent?.authorization.replace(/^DPoP /, "") ?? "";
  expect(sent?.authorization).toMatch(/^DPoP access-\d+$/);
  const proof = await checkProof(sent?.dpop ?? null, "POST", `${API}/api/v1/jobs/capture`, token);
  expect(proof?.claims).toMatchObject({ htm: "POST", htu: `${API}/api/v1/jobs/capture` });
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
