// Test helper only: a pretend CareerOS API for the unit tests. Nothing in entrypoints/ imports it.
import { vi } from "vitest";
import { authReply, createAuth } from "./auth";
import { codeChallengeS256 } from "./pkce";
import type { seenByUser } from "./visibility";

export const API = "http://localhost:8000";
export const REDIRECT = "https://careeros-test-id.chromiumapp.org/";
export const EXTENSION_ID = "careeros-test-id";
export const EXTENSION_URL = `chrome-extension://${EXTENSION_ID}/`;
export const popup = { id: EXTENSION_ID, url: `${EXTENSION_URL}popup.html` };
export const popupInTab = { ...popup, tab: { id: 3 } };
export const contentScript = {
  id: EXTENSION_ID,
  url: "https://boards.greenhouse.io/examplebank/jobs/4242",
  tab: { id: 7 },
};
export const otherExtension = { id: "other", url: "chrome-extension://other/popup.html" };

type Call = {
  url: string;
  method: string;
  form: URLSearchParams;
  json: unknown;
  headers: Headers;
};

/** A pretend CareerOS API that follows the same OAuth rules as the real one. */
export function fakeApi() {
  const api = {
    calls: [] as Call[],
    authorizeUrl: new URL("about:blank"),
    tokenType: "Bearer",
    meAnswers: [] as number[],
    // Forced answers for the next capture requests, before the normal ones.
    captureAnswers: [] as Response[],
    snapshotAnswers: [] as Response[],
    // Forced answers for the next refresh requests; like the real server, they leave the token unused.
    refreshAnswers: [] as Response[],
    // What the sign-in window hands back.
    answer: (state: string): Record<string, string> => ({ code: "code-1", state, iss: API }),
  };
  let issued = 0;
  let challenge = "";
  const liveRefresh = new Set<string>();
  let liveAccess = "";
  let captured = false;
  let applied = false;

  const tokens = () => {
    issued += 1;
    liveAccess = `access-${issued}`;
    liveRefresh.add(`refresh-${issued}`);
    return Response.json({
      access_token: liveAccess,
      token_type: api.tokenType,
      expires_in: 900,
      refresh_token: `refresh-${issued}`,
      scope: "jobs:save fill:read",
    });
  };
  const endEverything = () => {
    liveRefresh.clear();
    liveAccess = "";
  };

  const fetch = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(
    async (url, init = {}) => {
      const form = new URLSearchParams(init.body instanceof URLSearchParams ? init.body : "");
      const json: unknown = typeof init.body === "string" ? JSON.parse(init.body) : null;
      const headers = new Headers(init.headers);
      api.calls.push({ url, method: init.method ?? "GET", form, json, headers });
      const path = url.slice(API.length);
      if (path === "/oauth/token") {
        if (form.get("client_id") !== "careeros-extension")
          return Response.json({ error: "invalid_client" }, { status: 400 });
        if (form.get("grant_type") === "authorization_code") {
          const good =
            form.get("code") === "code-1" &&
            form.get("redirect_uri") === REDIRECT &&
            (await codeChallengeS256(form.get("code_verifier") ?? "")) === challenge;
          return good ? tokens() : Response.json({ error: "invalid_grant" }, { status: 400 });
        }
        const forced = api.refreshAnswers.shift();
        if (forced) return forced;
        const old = form.get("refresh_token") ?? "";
        if (!liveRefresh.delete(old)) {
          // An old refresh token used again ends the whole sign-in, as on the real server.
          endEverything();
          return Response.json({ error: "invalid_grant" }, { status: 400 });
        }
        return tokens();
      }
      if (path === "/oauth/revoke") {
        endEverything();
        return new Response(null, { status: 200 });
      }
      const signedIn =
        liveAccess !== "" && headers.get("authorization") === `${api.tokenType} ${liveAccess}`;
      if (path === "/api/v1/me") {
        const forced = api.meAnswers.shift();
        if (forced === 401 || !signedIn) return new Response(null, { status: 401 });
        return Response.json({ email: "ravi@example.com", name: "Ravi" });
      }
      if (path === "/api/v1/jobs/capture" && init.method === "POST") {
        const forced = api.captureAnswers.shift();
        if (forced) return forced;
        if (!signedIn) return new Response(null, { status: 401 });
        const company = fieldsOf(fieldsOf(json).get("posting")).get("company");
        const card = { id: "job-1", company: null, company_as_given: { value: company ?? null } };
        const known = captured;
        captured = true;
        return Response.json(card, { status: known ? 200 : 201 });
      }
      if (path === "/api/v1/profiles/default/fill-snapshot") {
        const forced = api.snapshotAnswers.shift();
        if (forced) return forced;
        if (!signedIn) return new Response(null, { status: 401 });
        return Response.json(MEERA_SNAPSHOT, { headers: { "Cache-Control": "no-store" } });
      }
      if (path === "/api/v1/applications" && init.method === "POST") {
        if (!signedIn) return new Response(null, { status: 401 });
        if (fieldsOf(json).get("job_id") !== "job-1") return problem(404, "not_found");
        const known = applied;
        applied = true;
        return Response.json({ id: "application-1" }, { status: known ? 200 : 201 });
      }
      return new Response(null, { status: 404 });
    },
  );

  const session = new Map<string, unknown>();
  const store = {
    get: async (key: string) => (session.has(key) ? { [key]: session.get(key) } : {}),
    set: async (items: Record<string, unknown>) => {
      for (const [key, value] of Object.entries(items)) session.set(key, value);
    },
    remove: async (key: string) => void session.delete(key),
  };

  type Launch = (details: { url: string; interactive: boolean }) => Promise<string | undefined>;
  const launchWebAuthFlow = vi.fn<Launch>(async ({ url }) => {
    api.authorizeUrl = new URL(url);
    challenge = api.authorizeUrl.searchParams.get("code_challenge") ?? "";
    const state = api.authorizeUrl.searchParams.get("state") ?? "";
    return `${REDIRECT}?${new URLSearchParams(api.answer(state))}`;
  });

  const auth = createAuth({ api: API, redirectUrl: REDIRECT, launchWebAuthFlow, session: store });
  const ask = (type: string, sender: object = popup) =>
    authReply({ type }, sender, EXTENSION_URL, auth);
  const grants = (type: string) => api.calls.filter((c) => c.form.get("grant_type") === type);
  const meCalls = () => api.calls.filter((c) => c.url === `${API}/api/v1/me`);
  return { api, auth, ask, fetch, session, launchWebAuthFlow, grants, meCalls };
}

/** A fill snapshot as the API sends it: every field may be null; nothing about work status. */
export const MEERA_SNAPSHOT = {
  first_name: "Meera",
  last_name: "Iyer",
  full_name: "Meera Iyer",
  email: "meera@example.com",
  phone: "+1 555 0142",
  city: "Dallas",
  state: "Texas",
  country: "United States",
  linkedin_url: "https://www.linkedin.com/in/meera-example",
  github_url: null,
  website_url: null,
  years_experience: 7,
  current_title: "Data Engineer",
  current_company: "Example Bank",
  rate_expectation: { tax_term: "c2c", amount: "85.00", currency: "USD", period: "hour" },
};

/** The API's error body: a stable code plus a message for people. */
export function problem(status: number, code: string): Response {
  return Response.json({ error: { code, message: "Shown only by the web app." } }, { status });
}

function fieldsOf(body: unknown): Map<string, unknown> {
  return new Map(typeof body === "object" && body !== null ? Object.entries(body) : []);
}

/** An embedded frame whose browser supports isVisible but whose observer never answers. */
export function silentFrame() {
  const disconnect = vi.fn<() => void>();
  class SilentObserver {
    observe() {}
    disconnect = disconnect;
  }
  const win = {
    top: {},
    IntersectionObserver: SilentObserver,
    IntersectionObserverEntry: { prototype: { isVisible: false } },
  } as unknown as Parameters<typeof seenByUser>[0];
  return { win, disconnect };
}
