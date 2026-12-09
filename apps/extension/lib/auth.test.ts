import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { authReply, createAuth, MESSAGES } from "./auth";
import { codeChallengeS256 } from "./pkce";

const API = "http://localhost:8000";
const REDIRECT = "https://careeros-test-id.chromiumapp.org/";
const EXTENSION_ID = "careeros-test-id";
const EXTENSION_URL = `chrome-extension://${EXTENSION_ID}/`;
const popup = { id: EXTENSION_ID, url: `${EXTENSION_URL}popup.html` };
const popupInTab = { ...popup, tab: { id: 3 } };
const contentScript = {
  id: EXTENSION_ID,
  url: "https://boards.greenhouse.io/examplebank/jobs/4242",
  tab: { id: 7 },
};
const otherExtension = { id: "other", url: "chrome-extension://other/popup.html" };

type Call = { url: string; method: string; form: URLSearchParams; headers: Headers };

/** A pretend CareerOS API that follows the same OAuth rules as the real one. */
function fakeApi() {
  const api = {
    calls: [] as Call[],
    authorizeUrl: new URL("about:blank"),
    tokenType: "Bearer",
    meAnswers: [] as number[],
    // What the sign-in window hands back.
    answer: (state: string): Record<string, string> => ({ code: "code-1", state, iss: API }),
  };
  let issued = 0;
  let challenge = "";
  const liveRefresh = new Set<string>();
  let liveAccess = "";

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
      const headers = new Headers(init.headers);
      api.calls.push({ url, method: init.method ?? "GET", form, headers });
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
      if (path === "/api/v1/me") {
        const forced = api.meAnswers.shift();
        const good =
          liveAccess && headers.get("authorization") === `${api.tokenType} ${liveAccess}`;
        if (forced === 401 || !good) return new Response(null, { status: 401 });
        return Response.json({ email: "ravi@example.com", name: "Ravi" });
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
  return { api, ask, fetch, session, launchWebAuthFlow, grants, meCalls };
}

let server: ReturnType<typeof fakeApi>;
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  server = fakeApi();
  vi.stubGlobal("fetch", server.fetch);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("sign-in with OAuth 2.1 and PKCE", () => {
  it("signs in through the consent window and shows the account's email", async () => {
    await expect(server.ask("sign-in")).resolves.toEqual({
      signedIn: true,
      email: "ravi@example.com",
    });
    const sent = server.api.authorizeUrl;
    expect(sent.origin + sent.pathname).toBe(`${API}/oauth/authorize`);
    expect(Object.fromEntries(sent.searchParams)).toMatchObject({
      client_id: "careeros-extension",
      response_type: "code",
      redirect_uri: REDIRECT,
      scope: "jobs:save fill:read",
      code_challenge_method: "S256",
    });
    expect(sent.searchParams.get("state")).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(server.launchWebAuthFlow).toHaveBeenCalledWith(
      expect.objectContaining({ interactive: true }),
    );
    const [exchange] = server.grants("authorization_code");
    expect(exchange?.method).toBe("POST");
    expect(exchange?.headers.get("content-type")).toBe("application/x-www-form-urlencoded");
    expect(server.session.get("refreshToken")).toBe("refresh-1");
    expect(server.meCalls()[0]?.headers.get("authorization")).toBe("Bearer access-1");
  });

  it("refuses an answer whose state is not the one it sent", async () => {
    server.api.answer = () => ({ code: "code-1", state: "someone-elses-state", iss: API });
    await expect(server.ask("sign-in")).resolves.toEqual({
      signedIn: false,
      error: MESSAGES.retry,
    });
    expect(server.api.calls).toEqual([]);
  });

  it("refuses an answer from a different issuer", async () => {
    server.api.answer = (state) => ({ code: "code-1", state, iss: "https://evil.example.com" });
    await expect(server.ask("sign-in")).resolves.toEqual({
      signedIn: false,
      error: "Sign-in answer was not from CareerOS",
    });
    expect(server.api.calls).toEqual([]);
  });

  it("refuses an answer with no issuer, since CareerOS always sends one", async () => {
    server.api.answer = (state) => ({ code: "code-1", state });
    await expect(server.ask("sign-in")).resolves.toEqual({
      signedIn: false,
      error: MESSAGES.notCareerOS,
    });
    expect(server.api.calls).toEqual([]);
  });

  it("refuses an issuer that only looks like the API base", async () => {
    for (const iss of [`${API}/`, "http://LOCALHOST:8000", "http://localhost:8000.evil.example"]) {
      server.api.answer = (state) => ({ code: "code-1", state, iss });
      await expect(server.ask("sign-in")).resolves.toMatchObject({ error: MESSAGES.notCareerOS });
    }
    expect(server.api.calls).toEqual([]);
  });

  it("accepts an issuer equal to the API base", async () => {
    server.api.answer = (state) => ({ code: "code-1", state, iss: API });
    await expect(server.ask("sign-in")).resolves.toEqual({
      signedIn: true,
      email: "ravi@example.com",
    });
  });

  it("says to sign in on the web first when the window is closed", async () => {
    server.launchWebAuthFlow.mockRejectedValueOnce(new Error("The user did not approve access."));
    await expect(server.ask("sign-in")).resolves.toEqual({
      signedIn: false,
      error: "Sign in to CareerOS in this browser first, then try again.",
    });
  });

  it("says so in plain words when the user declines", async () => {
    server.api.answer = (state) => ({ error: "access_denied", state, iss: API });
    await expect(server.ask("sign-in")).resolves.toEqual({
      signedIn: false,
      error: MESSAGES.declined,
    });
  });

  it("uses the token type the server gives, not a fixed one", async () => {
    server.api.tokenType = "DPoP";
    await expect(server.ask("sign-in")).resolves.toMatchObject({ signedIn: true });
    expect(server.meCalls()[0]?.headers.get("authorization")).toBe("DPoP access-1");
  });
});

describe("refresh", () => {
  it("refreshes a minute before expiry, keeps the new refresh token and never resends an old one", async () => {
    await server.ask("sign-in");
    vi.advanceTimersByTime(841_000);
    await expect(server.ask("auth-status")).resolves.toMatchObject({ signedIn: true });
    vi.advanceTimersByTime(841_000);
    await expect(server.ask("auth-status")).resolves.toMatchObject({ signedIn: true });
    const sent = server.grants("refresh_token").map((c) => c.form.get("refresh_token"));
    expect(sent).toEqual(["refresh-1", "refresh-2"]);
    expect(server.session.get("refreshToken")).toBe("refresh-3");
  });

  it("does not refresh while the access token has more than a minute left", async () => {
    await server.ask("sign-in");
    vi.advanceTimersByTime(839_000);
    await server.ask("auth-status");
    expect(server.grants("refresh_token")).toEqual([]);
  });

  it("makes only one refresh request when two are needed at once", async () => {
    await server.ask("sign-in");
    vi.advanceTimersByTime(900_000);
    const replies = await Promise.all([server.ask("auth-status"), server.ask("auth-status")]);
    expect(replies).toEqual([
      { signedIn: true, email: "ravi@example.com" },
      { signedIn: true, email: "ravi@example.com" },
    ]);
    expect(server.grants("refresh_token")).toHaveLength(1);
  });

  it("refreshes once on a 401 and tries again only once", async () => {
    await server.ask("sign-in");
    server.api.meAnswers.push(401);
    await expect(server.ask("auth-status")).resolves.toMatchObject({ signedIn: true });
    expect(server.grants("refresh_token")).toHaveLength(1);

    const before = server.meCalls().length;
    server.api.meAnswers.push(401, 401, 401);
    await expect(server.ask("auth-status")).resolves.toEqual({
      signedIn: false,
      error: MESSAGES.ended,
    });
    expect(server.meCalls()).toHaveLength(before + 2);
    expect(server.grants("refresh_token")).toHaveLength(2);
    expect(server.session.size).toBe(0);
  });

  it("is signed out, without calling the API, when there is no stored sign-in", async () => {
    await expect(server.ask("auth-status")).resolves.toEqual({ signedIn: false });
    expect(server.api.calls).toEqual([]);
  });
});

describe("sign-out", () => {
  it("revokes the refresh token and forgets everything", async () => {
    await server.ask("sign-in");
    await expect(server.ask("sign-out")).resolves.toEqual({ signedIn: false });
    const revoke = server.api.calls.at(-1);
    expect(revoke?.url).toBe(`${API}/oauth/revoke`);
    expect(revoke?.method).toBe("POST");
    expect(revoke?.headers.get("content-type")).toBe("application/x-www-form-urlencoded");
    expect(revoke?.form.get("token")).toBe("refresh-1");
    expect(server.session.size).toBe(0);
    const before = server.api.calls.length;
    await expect(server.ask("auth-status")).resolves.toEqual({ signedIn: false });
    expect(server.api.calls).toHaveLength(before);
  });
});

describe("who may ask", () => {
  it("never gives a token to a content script, a web page or another extension", async () => {
    const replies = [await server.ask("sign-in"), await server.ask("auth-status")];
    for (const sender of [contentScript, otherExtension, { id: EXTENSION_ID }, {}]) {
      for (const type of ["sign-in", "auth-status", "sign-out"]) {
        await expect(server.ask(type, sender)).resolves.toBe(undefined);
      }
    }
    vi.advanceTimersByTime(900_000);
    replies.push(await server.ask("auth-status"), await server.ask("sign-out"));
    expect(JSON.stringify(replies)).not.toMatch(/access-|refresh-|code-1/);
  });

  it("answers our own popup page even when it is open in a tab", async () => {
    await expect(server.ask("auth-status", popupInTab)).resolves.toEqual({ signedIn: false });
  });

  it("ignores unknown messages, even ones named like object methods", async () => {
    await expect(server.ask("token")).resolves.toBe(undefined);
    await expect(server.ask("toString")).resolves.toBe(undefined);
  });

  it("sends every request to the API base and nowhere else", async () => {
    await server.ask("sign-in");
    server.api.meAnswers.push(401);
    vi.advanceTimersByTime(900_000);
    await server.ask("auth-status");
    await server.ask("sign-out");
    expect(server.api.calls.length).toBeGreaterThan(4);
    for (const call of server.api.calls) expect(call.url.startsWith(`${API}/`)).toBe(true);
  });
});
