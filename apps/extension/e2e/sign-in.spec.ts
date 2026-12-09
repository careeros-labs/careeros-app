import { expect, test as base, type BrowserContext, type Page } from "@playwright/test";
import { createHash } from "node:crypto";
import path from "node:path";

// The test build (`pnpm build:e2e`): the same code, except that the sign-in window is replaced by
// a plain request to the authorize address, because Playwright cannot drive Chrome's window.
const EXTENSION = path.resolve(import.meta.dirname, "../.output/chrome-mv3-e2e");
const API = "http://localhost:8000";

const s256 = (verifier: string) => createHash("sha256").update(verifier).digest("base64url");

/** A pretend CareerOS API with the real OAuth rules: PKCE checked, refresh tokens used once. */
function fakeApi() {
  const seen = {
    paths: [] as string[],
    issued: [] as string[],
    refreshSent: [] as string[],
    revoked: [] as string[],
  };
  let challenge = "";
  let issued = 0;
  let liveRefresh = "";
  let liveAccess = "";
  const tokens = () => {
    issued += 1;
    liveAccess = `access-${issued}`;
    liveRefresh = `refresh-${issued}`;
    seen.issued.push(liveRefresh);
    // 30 s is inside the one-minute early window, so every later request refreshes first.
    return {
      access_token: liveAccess,
      token_type: "Bearer",
      expires_in: 30,
      refresh_token: liveRefresh,
    };
  };
  return {
    seen,
    async handle(url: URL, method: string, body: string, auth: string) {
      seen.paths.push(`${method} ${url.pathname}`);
      const form = new URLSearchParams(body);
      if (url.pathname === "/oauth/authorize") {
        const q = url.searchParams;
        challenge = q.get("code_challenge") ?? "";
        if (
          q.get("client_id") !== "careeros-extension" ||
          q.get("code_challenge_method") !== "S256"
        )
          return { status: 400, body: "" };
        const back = new URLSearchParams({ code: "code-1", state: q.get("state") ?? "", iss: API });
        return { status: 200, body: `${q.get("redirect_uri")}?${back}` };
      }
      if (url.pathname === "/oauth/token" && form.get("grant_type") === "authorization_code") {
        const good =
          form.get("code") === "code-1" &&
          s256(form.get("code_verifier") ?? "") === challenge &&
          form.get("redirect_uri")?.endsWith(".chromiumapp.org/");
        return good
          ? { status: 200, json: tokens() }
          : { status: 400, json: { error: "invalid_grant" } };
      }
      if (url.pathname === "/oauth/token" && form.get("grant_type") === "refresh_token") {
        const old = form.get("refresh_token") ?? "";
        seen.refreshSent.push(old);
        if (old !== liveRefresh) return { status: 400, json: { error: "invalid_grant" } };
        return { status: 200, json: tokens() };
      }
      if (url.pathname === "/oauth/revoke") {
        seen.revoked.push(form.get("token") ?? "");
        liveRefresh = liveAccess = "";
        return { status: 200, body: "" };
      }
      if (url.pathname === "/api/v1/me" && liveAccess && auth === `Bearer ${liveAccess}`)
        return { status: 200, json: { email: "ravi@example.com", name: "Ravi" } };
      return { status: 401, body: "" };
    },
  };
}

const test = base.extend<{ api: ReturnType<typeof fakeApi>; context: BrowserContext; popup: Page }>(
  {
    // Playwright reads fixture names from the first argument's pattern, so it must be `{}` here.
    // oxlint-disable-next-line no-empty-pattern
    api: async ({}, use) => use(fakeApi()),
    context: async ({ playwright, api }, use) => {
      const context = await playwright.chromium.launchPersistentContext("", {
        channel: "chromium",
        args: [`--disable-extensions-except=${EXTENSION}`, `--load-extension=${EXTENSION}`],
      });
      // Never the real internet: the API is answered here, everything else is refused.
      await context.route("**/*", async (route) => {
        const request = route.request();
        const url = new URL(request.url());
        if (!url.protocol.startsWith("http")) return route.continue();
        if (url.origin !== API) return route.abort();
        const answer = await api.handle(
          url,
          request.method(),
          request.postData() ?? "",
          (await request.headerValue("authorization")) ?? "",
        );
        return "json" in answer
          ? route.fulfill({ status: answer.status, json: answer.json })
          : route.fulfill({ status: answer.status, body: answer.body });
      });
      await use(context);
      await context.close();
    },
    popup: async ({ context }, use) => {
      const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
      const popup = await context.newPage();
      await popup.goto(`chrome-extension://${new URL(worker.url()).host}/popup.html`);
      await use(popup);
    },
  },
);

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
