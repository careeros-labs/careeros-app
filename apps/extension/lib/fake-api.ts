// Test helper only: a pretend CareerOS API for the unit tests. Nothing in entrypoints/ imports it.
import { vi } from "vitest";
import { authReply, createAuth } from "./auth";
import { checkProof } from "./dpop-check";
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
    // "DPoP": like the real server, a code exchange with a good proof binds the sign-in to that
    // key and answers DPoP. "Bearer": an older server that ignores proofs.
    tokenType: "Bearer",
    meAnswers: [] as number[],
    // Forced answers for the next capture requests, before the normal ones.
    captureAnswers: [] as Response[],
    snapshotAnswers: [] as Response[],
    questionMapAnswers: [] as Response[],
    switchesAnswers: [] as Response[],
    switches: {} as Record<string, string>,
    // Forced answers for the next resume downloads; with none the person has no resume (404).
    resumeAnswers: [] as Response[],
    confirmAnswers: [] as Response[],
    // Forced answers for the next refresh requests; like the real server, they leave the token unused.
    refreshAnswers: [] as Response[],
    // What the sign-in window hands back.
    answer: (state: string): Record<string, string> => ({ code: "code-1", state, iss: API }),
  };
  let issued = 0;
  let challenge = "";
  const liveRefresh = new Set<string>();
  let liveAccess = "";
  // The key the sign-in is bound to ("" = Bearer), and every proof id seen: one proof works once.
  let boundKey = "";
  const usedJtis = new Set<string>();
  let captured = false;
  let applied = false;

  const tokens = () => {
    issued += 1;
    liveAccess = `access-${issued}`;
    liveRefresh.add(`refresh-${issued}`);
    return Response.json({
      access_token: liveAccess,
      token_type: boundKey ? "DPoP" : "Bearer",
      expires_in: 900,
      refresh_token: `refresh-${issued}`,
      scope: "jobs:save fill:read",
    });
  };
  const endEverything = () => {
    liveRefresh.clear();
    liveAccess = "";
    boundKey = "";
  };
  /** The proof's key, when the header holds one good, unused proof for this request. */
  const proofKey = async (headers: Headers, method: string, url: string, token?: string) => {
    const proof = await checkProof(headers.get("dpop"), method, url, token);
    const jti = String(proof?.claims["jti"]);
    if (!proof || usedJtis.has(jti)) return null;
    usedJtis.add(jti);
    return proof.key;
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
        const key = api.tokenType === "DPoP" ? await proofKey(headers, "POST", url) : null;
        if (api.tokenType === "DPoP" && headers.has("dpop") && !key)
          return Response.json({ error: "invalid_dpop_proof" }, { status: 400 });
        if (form.get("grant_type") === "authorization_code") {
          boundKey = key ?? "";
          const good =
            form.get("code") === "code-1" &&
            form.get("redirect_uri") === REDIRECT &&
            (await codeChallengeS256(form.get("code_verifier") ?? "")) === challenge;
          return good ? tokens() : Response.json({ error: "invalid_grant" }, { status: 400 });
        }
        const forced = api.refreshAnswers.shift();
        if (forced) return forced;
        const old = form.get("refresh_token") ?? "";
        // A proof by another key, or none, is refused without spending the token or ending anything.
        if (liveRefresh.has(old) && (key ?? "") !== boundKey)
          return Response.json({ error: "invalid_grant" }, { status: 400 });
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
      const method = init.method ?? "GET";
      const signedIn =
        liveAccess !== "" &&
        (boundKey
          ? headers.get("authorization") === `DPoP ${liveAccess}` &&
            (await proofKey(headers, method, url, liveAccess)) === boundKey
          : headers.get("authorization") === `Bearer ${liveAccess}`);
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
      if (path === "/api/v1/profiles/default/fill-resume") {
        const forced = api.resumeAnswers.shift();
        if (forced) return forced;
        return new Response(null, { status: signedIn ? 404 : 401 });
      }
      if (path === "/api/v1/fill/question-map/switches") {
        const forced = api.switchesAnswers.shift();
        if (forced) return forced;
        if (!signedIn) return new Response(null, { status: 401 });
        if (method === "PUT")
          api.switches = fieldsOf(json).get("switches") as Record<string, string>;
        return Response.json({ switches: api.switches });
      }
      if (path === "/api/v1/fill/question-map" && method === "PUT") {
        const forced = api.confirmAnswers.shift();
        if (forced) return forced;
        if (!signedIn) return new Response(null, { status: 401 });
        return new Response(null, { status: 204 });
      }
      if (path.startsWith("/api/v1/fill/question-map?")) {
        const forced = api.questionMapAnswers.shift();
        if (forced) return forced;
        if (!signedIn) return new Response(null, { status: 401 });
        return Response.json(QUESTION_MAP);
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

  // chrome.storage.session and .local, and IndexedDB, which keeps a structured clone of the key.
  const session = new Map<string, unknown>();
  const local = new Map<string, unknown>();
  const storeOf = (map: Map<string, unknown>) => ({
    get: async (key: string) => (map.has(key) ? { [key]: map.get(key) } : {}),
    set: async (items: Record<string, unknown>) => {
      for (const [key, value] of Object.entries(items)) map.set(key, value);
    },
    remove: async (key: string) => void map.delete(key),
  });
  const savedKeys = new Map<string, CryptoKeyPair>();
  const keys = {
    get: async () => savedKeys.get("dpop"),
    set: async (pair: CryptoKeyPair) => void savedKeys.set("dpop", structuredClone(pair)),
    remove: async () => void savedKeys.delete("dpop"),
  };

  type Launch = (details: { url: string; interactive: boolean }) => Promise<string | undefined>;
  const launchWebAuthFlow = vi.fn<Launch>(async ({ url }) => {
    api.authorizeUrl = new URL(url);
    challenge = api.authorizeUrl.searchParams.get("code_challenge") ?? "";
    const state = api.authorizeUrl.searchParams.get("state") ?? "";
    return `${REDIRECT}?${new URLSearchParams(api.answer(state))}`;
  });

  const start = () =>
    createAuth({
      api: API,
      redirectUrl: REDIRECT,
      launchWebAuthFlow,
      session: storeOf(session),
      local: storeOf(local),
      keys,
    });
  let auth = start();
  /** Chrome stopped the worker: everything in its memory is gone, the stores are kept. */
  const restartWorker = () => {
    auth = start();
  };
  const ask = (type: string, sender: object = popup) =>
    authReply({ type }, sender, EXTENSION_URL, auth);
  const grants = (type: string) => api.calls.filter((c) => c.form.get("grant_type") === type);
  const meCalls = () => api.calls.filter((c) => c.url === `${API}/api/v1/me`);
  return {
    api,
    get auth() {
      return auth;
    },
    ask,
    fetch,
    session,
    local,
    savedKeys,
    restartWorker,
    launchWebAuthFlow,
    grants,
    meCalls,
  };
}

/** A fill snapshot as the API sends it: every field may be null; nothing about work status. */
/** GET /api/v1/fill/question-map: yours first, then what 10+ people confirmed. Keys, never answers. */
export const QUESTION_MAP = {
  items: [
    { field_path: "q_17", question_hash: "0a1b2c3d", answer_key: "firstName", source: "you" },
    { field_path: "q_17", question_hash: "0a1b2c3d", answer_key: "lastName", source: "people" },
    {
      field_path: "q_18",
      question_hash: "11112222",
      answer_key: "notice_period",
      source: "people",
    },
    { field_path: "q_19", question_hash: "Meera Iyer", answer_key: "email", source: "people" },
    { field_path: "q_20", question_hash: "33334444", answer_key: "city", source: "people" },
  ],
};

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
