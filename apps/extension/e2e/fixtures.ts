import { expect, test as base, type BrowserContext, type Page } from "@playwright/test";
import { createHash } from "node:crypto";
import path from "node:path";
import { checkProof } from "../lib/dpop-check";
import { SAMPLE_SNAPSHOT } from "../lib/sample-profile";
import { ATS_CASES, COPY_ONLY, EMBEDDED, HIDDEN_EMBEDS, JOB_PAGE } from "./ats-pages";

// The test build (`pnpm build:e2e`): the same code, except that the sign-in window is replaced by
// a plain request to the authorize address, because Playwright cannot drive Chrome's window.
const EXTENSION = path.resolve(import.meta.dirname, "../.output/chrome-mv3-e2e");
export const API = "http://localhost:8000";

// Fixture pages by address; every other address outside the API is refused.
const PAGES: Record<string, string> = {
  ...Object.fromEntries(ATS_CASES.map((c) => [c.url, c.html])),
  [JOB_PAGE.url]: JOB_PAGE.html,
  "https://careers.example.com/apply": ATS_CASES[0]?.html ?? "",
  [COPY_ONLY.url]: COPY_ONLY.html,
  [EMBEDDED.url]: EMBEDDED.html,
  ...EMBEDDED.frames,
  ...Object.fromEntries(
    HIDDEN_EMBEDS.flatMap((page) => [
      [page.url, page.html],
      [page.formUrl, ATS_CASES[0]?.html ?? ""],
    ]),
  ),
};

const s256 = (verifier: string) => createHash("sha256").update(verifier).digest("base64url");

/**
 * A pretend CareerOS API with the real OAuth rules: PKCE checked, refresh tokens used once, and
 * DPoP as on the server: a code exchange with a good proof binds the sign-in to that key, and
 * from then on every refresh and API call needs a new proof by it.
 */
function fakeApi() {
  let switches: Record<string, string> = {};
  const seen = {
    paths: [] as string[],
    issued: [] as string[],
    refreshSent: [] as string[],
    revoked: [] as string[],
    captured: [] as unknown[],
    applied: [] as unknown[],
    snapshots: 0,
    resumes: 0,
    tokenTypes: [] as string[],
    // The Authorization and DPoP headers of each capture request, as sent.
    captureHeaders: [] as { authorization: string; dpop: string }[],
  };
  // The next capture or snapshot answer, when a test wants an error.
  type Answer = { status: number; json: unknown } | null;
  const next = { capture: null as Answer, snapshot: null as Answer };
  let challenge = "";
  let issued = 0;
  let liveRefresh = "";
  let liveAccess = "";
  let boundKey = "";
  const usedJtis = new Set<string>();
  /** The key of a good, unused proof for this request; "" when there is none. */
  const proofKey = async (proof: string, method: string, url: URL, token?: string) => {
    const checked = await checkProof(proof || null, method, url.href, token);
    const jti = String(checked?.claims["jti"]);
    if (!checked || usedJtis.has(jti)) return "";
    usedJtis.add(jti);
    return checked.key;
  };
  const tokens = () => {
    issued += 1;
    liveAccess = `access-${issued}`;
    liveRefresh = `refresh-${issued}`;
    seen.issued.push(liveRefresh);
    seen.tokenTypes.push(boundKey ? "DPoP" : "Bearer");
    // 30 s is inside the one-minute early window, so every later request refreshes first.
    return {
      access_token: liveAccess,
      token_type: boundKey ? "DPoP" : "Bearer",
      expires_in: 30,
      refresh_token: liveRefresh,
    };
  };
  return {
    seen,
    next,
    async handle(url: URL, method: string, body: string, auth: string, proof: string) {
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
      const tokenKey = url.pathname === "/oauth/token" ? await proofKey(proof, method, url) : "";
      if (proof && url.pathname === "/oauth/token" && !tokenKey)
        return { status: 400, json: { error: "invalid_dpop_proof" } };
      if (url.pathname === "/oauth/token" && form.get("grant_type") === "authorization_code") {
        boundKey = tokenKey;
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
        if (old !== liveRefresh || tokenKey !== boundKey)
          return { status: 400, json: { error: "invalid_grant" } };
        return { status: 200, json: tokens() };
      }
      if (url.pathname === "/oauth/revoke") {
        seen.revoked.push(form.get("token") ?? "");
        liveRefresh = liveAccess = boundKey = "";
        return { status: 200, body: "" };
      }
      const signedIn = boundKey
        ? auth === `DPoP ${liveAccess}` &&
          (await proofKey(proof, method, url, liveAccess)) === boundKey
        : auth === `Bearer ${liveAccess}`;
      if (!liveAccess || !signedIn) return { status: 401, body: "" };
      if (url.pathname === "/api/v1/me")
        return { status: 200, json: { email: "ravi@example.com", name: "Ravi" } };
      if (url.pathname === "/api/v1/profiles/default/fill-snapshot") {
        seen.snapshots += 1;
        const forced = next.snapshot;
        next.snapshot = null;
        // Fictional values that look real; the same person as the form expectations.
        return forced ?? { status: 200, json: SAMPLE_SNAPSHOT };
      }
      if (url.pathname === "/api/v1/profiles/default/fill-resume") {
        seen.resumes += 1;
        return {
          status: 200,
          body: Buffer.from("%PDF-1.4 fake"),
          headers: {
            "Content-Type": "application/pdf",
            "Content-Disposition": 'attachment; filename="ravi-kumar.pdf"',
            "Cache-Control": "no-store",
          },
        };
      }
      // The question map (CO-APP-14) takes the extension's token, as on the real API.
      if (url.pathname === "/api/v1/fill/question-map" && method === "GET")
        return { status: 200, json: { items: [] } };
      if (url.pathname === "/api/v1/fill/question-map" && method === "PUT")
        return { status: 204, body: "" };
      // Fill switches (CO-PROF-07): one list for the popup and web Settings.
      if (url.pathname === "/api/v1/fill/question-map/switches") {
        if (method === "PUT") switches = JSON.parse(body).switches;
        return { status: 200, json: { switches } };
      }
      if (url.pathname === "/api/v1/jobs/capture" && method === "POST") {
        seen.captured.push(JSON.parse(body));
        seen.captureHeaders.push({ authorization: auth, dpop: proof });
        const forced = next.capture;
        next.capture = null;
        return forced ?? { status: 201, json: { id: "job-1", company: null } };
      }
      if (url.pathname === "/api/v1/applications" && method === "POST") {
        seen.applied.push(JSON.parse(body));
        return { status: 201, json: { id: "application-1" } };
      }
      return { status: 401, body: "" };
    },
  };
}

export const test = base.extend<{
  api: ReturnType<typeof fakeApi>;
  context: BrowserContext;
  popup: Page;
}>({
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
      const page = PAGES[url.href];
      if (page) return route.fulfill({ body: page, contentType: "text/html; charset=utf-8" });
      if (url.origin !== API) return route.abort();
      const answer = await api.handle(
        url,
        request.method(),
        request.postData() ?? "",
        (await request.headerValue("authorization")) ?? "",
        (await request.headerValue("dpop")) ?? "",
      );
      return "json" in answer
        ? route.fulfill({ status: answer.status, json: answer.json })
        : route.fulfill({
            status: answer.status,
            body: answer.body,
            ...("headers" in answer ? { headers: answer.headers } : {}),
          });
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
});

export { expect };

export async function signIn(popup: Page) {
  await popup.getByRole("button", { name: "Sign in" }).click();
  await expect(popup.getByText("Signed in as ravi@example.com")).toBeVisible();
}

// The popup acts on the active tab, so the page under test is brought to the front first.
export async function openInFront(context: BrowserContext, url: string) {
  const page = await context.newPage();
  await page.goto(url);
  await page.bringToFront();
  return page;
}

/** Waits until the worker knows `count` ATS frames in some tab (each frame says "ready" on load). */
export async function waitForFormFrames(context: BrowserContext, count = 1) {
  const worker = context.serviceWorkers()[0];
  if (!worker) throw new Error("no extension worker");
  await expect
    .poll(() =>
      worker.evaluate(async () => {
        // Runs inside the extension's worker, where `chrome` exists; this file has no types for it.
        type Session = { get(keys: null): Promise<Record<string, object | undefined>> };
        const { chrome } = globalThis as unknown as { chrome: { storage: { session: Session } } };
        const all = await chrome.storage.session.get(null);
        return Math.max(
          0,
          ...Object.entries(all)
            .filter(([key]) => key.startsWith("fillFrames:"))
            .map(([, frames]) => Object.keys(frames ?? {}).length),
        );
      }),
    )
    .toBeGreaterThanOrEqual(count);
}
