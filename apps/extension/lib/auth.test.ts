import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MESSAGES, retryAfterSeconds } from "./auth";
import { checkProof } from "./dpop-check";
import {
  API,
  contentScript,
  EXTENSION_ID,
  fakeApi,
  otherExtension,
  popupInTab,
  REDIRECT,
} from "./fake-api";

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

describe("a busy server (429) while refreshing", () => {
  const busy = (retryAfter: string) =>
    new Response(null, { status: 429, headers: { "Retry-After": retryAfter } });
  const sentRefresh = () => server.grants("refresh_token").map((c) => c.form.get("refresh_token"));

  it("keeps the refresh token and the sign-in, and says when to try again", async () => {
    await server.ask("sign-in");
    vi.advanceTimersByTime(900_000);
    server.api.refreshAnswers.push(busy("12"));
    await expect(server.ask("auth-status")).resolves.toEqual({
      signedIn: true,
      error: "CareerOS is busy. Try again in 12 s.",
    });
    expect(server.session.get("refreshToken")).toBe("refresh-1");
  });

  it("asks again only after Retry-After, then succeeds once with the same token", async () => {
    await server.ask("sign-in");
    vi.advanceTimersByTime(900_000);
    server.api.refreshAnswers.push(busy("12"));
    await server.ask("auth-status");
    vi.advanceTimersByTime(5_000);
    await expect(server.ask("auth-status")).resolves.toEqual({
      signedIn: true,
      error: "CareerOS is busy. Try again in 7 s.",
    });
    expect(sentRefresh()).toEqual(["refresh-1"]);
    vi.advanceTimersByTime(7_000);
    await expect(server.ask("auth-status")).resolves.toEqual({
      signedIn: true,
      email: "ravi@example.com",
    });
    expect(sentRefresh()).toEqual(["refresh-1", "refresh-1"]);
    expect(server.session.get("refreshToken")).toBe("refresh-2");
  });

  it("makes one request for callers waiting at the same time", async () => {
    await server.ask("sign-in");
    vi.advanceTimersByTime(900_000);
    server.api.refreshAnswers.push(busy("30"));
    const replies = await Promise.all([server.ask("auth-status"), server.ask("auth-status")]);
    expect(replies.map((reply) => reply?.error)).toEqual([
      "CareerOS is busy. Try again in 30 s.",
      "CareerOS is busy. Try again in 30 s.",
    ]);
    expect(sentRefresh()).toEqual(["refresh-1"]);
  });

  it("still signs out after a network error or a refused token", async () => {
    await server.ask("sign-in");
    vi.advanceTimersByTime(900_000);
    server.fetch.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await expect(server.ask("auth-status")).resolves.toEqual({
      signedIn: false,
      error: MESSAGES.unreachable,
    });
    expect(server.session.size).toBe(0);

    await server.ask("sign-in");
    vi.advanceTimersByTime(900_000);
    server.api.refreshAnswers.push(Response.json({ error: "invalid_grant" }, { status: 400 }));
    await expect(server.ask("auth-status")).resolves.toEqual({
      signedIn: false,
      error: MESSAGES.ended,
    });
    expect(server.session.size).toBe(0);
  });
});

describe("retryAfterSeconds", () => {
  const now = Date.parse("2026-12-09T12:00:00Z");

  it("reads seconds or an HTTP date", () => {
    expect(retryAfterSeconds("12", now)).toBe(12);
    expect(retryAfterSeconds("Wed, 09 Dec 2026 12:00:45 GMT", now)).toBe(45);
  });

  it("uses 30 s for a missing or bad value, waits at least 1 s and at most 300 s", () => {
    expect(retryAfterSeconds(null, now)).toBe(30);
    expect(retryAfterSeconds("soon", now)).toBe(30);
    expect(retryAfterSeconds("-5", now)).toBe(30);
    expect(retryAfterSeconds("0", now)).toBe(1);
    expect(retryAfterSeconds("Wed, 09 Dec 2026 11:00:00 GMT", now)).toBe(1);
    expect(retryAfterSeconds("86400", now)).toBe(300);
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

describe("DPoP: tokens bound to the extension's own key", () => {
  const TOKEN = `${API}/oauth/token`;
  const proofOf = (
    call: { headers: Headers } | undefined,
    method: string,
    url: string,
    token?: string,
  ) => checkProof(call?.headers.get("dpop") ?? null, method, url, token);
  beforeEach(() => {
    server.api.tokenType = "DPoP";
  });

  it("sends a proof with the code exchange, then DPoP and a fresh proof on every API call", async () => {
    await expect(server.ask("sign-in")).resolves.toEqual({
      signedIn: true,
      email: "ravi@example.com",
    });
    const exchange = await proofOf(server.grants("authorization_code")[0], "POST", TOKEN);
    expect(exchange?.claims).not.toHaveProperty("ath");
    const [me] = server.meCalls();
    expect(me?.headers.get("authorization")).toBe("DPoP access-1");
    const call = await proofOf(me, "GET", `${API}/api/v1/me`, "access-1");
    expect(call?.key).toBe(exchange?.key);
  });

  it("signs every refresh with the same key and never sends the same proof twice", async () => {
    await server.ask("sign-in");
    server.api.meAnswers.push(401);
    vi.advanceTimersByTime(900_000);
    await expect(server.ask("auth-status")).resolves.toMatchObject({ signedIn: true });
    const refreshes = server.grants("refresh_token");
    expect(refreshes.length).toBe(2);
    for (const refresh of refreshes)
      expect((await proofOf(refresh, "POST", TOKEN))?.claims).not.toHaveProperty("ath");
    const proofs = server.api.calls.map((call) => call.headers.get("dpop"));
    expect(proofs.every(Boolean)).toBe(true);
    expect(new Set(proofs).size).toBe(proofs.length);
  });

  it("keeps the refresh token in storage.local, so a Chrome restart keeps the sign-in", async () => {
    await server.ask("sign-in");
    expect(server.local.get("refreshToken")).toBe("refresh-1");
    expect(server.session.has("refreshToken")).toBe(false);
    // Chrome closed: the worker's memory and storage.session are gone; the key and local are not.
    server.session.clear();
    server.restartWorker();
    await expect(server.ask("auth-status")).resolves.toEqual({
      signedIn: true,
      email: "ravi@example.com",
    });
    expect(server.local.get("refreshToken")).toBe("refresh-2");
    // The same key as before the restart, still not extractable.
    const exchange = await proofOf(server.grants("authorization_code")[0], "POST", TOKEN);
    const refresh = await proofOf(server.grants("refresh_token")[0], "POST", TOKEN);
    expect(refresh?.key).toBe(exchange?.key);
    expect(server.savedKeys.get("dpop")?.privateKey.extractable).toBe(false);
  });

  it("is signed out when the key is lost, since the server refuses another key", async () => {
    await server.ask("sign-in");
    server.savedKeys.clear();
    server.restartWorker();
    await expect(server.ask("auth-status")).resolves.toEqual({
      signedIn: false,
      error: MESSAGES.ended,
    });
    expect(server.local.size).toBe(0);
  });

  it("deletes the key and the stored refresh token on sign-out; the next sign-in makes a new key", async () => {
    await server.ask("sign-in");
    const first = await proofOf(server.grants("authorization_code")[0], "POST", TOKEN);
    await server.ask("sign-out");
    expect(server.api.calls.at(-1)?.form.get("token")).toBe("refresh-1");
    expect(server.savedKeys.size).toBe(0);
    expect(server.local.size + server.session.size).toBe(0);
    await server.ask("sign-in");
    const second = await proofOf(server.grants("authorization_code")[1], "POST", TOKEN);
    expect(second?.key).toBeTruthy();
    expect(second?.key).not.toBe(first?.key);
  });

  it("behaves as before when the server still answers Bearer: no proof on API calls", async () => {
    server.api.tokenType = "Bearer";
    await server.ask("sign-in");
    const [me] = server.meCalls();
    expect(me?.headers.get("authorization")).toBe("Bearer access-1");
    expect(me?.headers.has("dpop")).toBe(false);
    expect(server.session.get("refreshToken")).toBe("refresh-1");
    expect(server.local.size).toBe(0);
  });

  it("keeps the refresh token where it was after a 429", async () => {
    await server.ask("sign-in");
    vi.advanceTimersByTime(900_000);
    server.api.refreshAnswers.push(
      new Response(null, { status: 429, headers: { "Retry-After": "5" } }),
    );
    await expect(server.ask("auth-status")).resolves.toMatchObject({ signedIn: true });
    expect(server.local.get("refreshToken")).toBe("refresh-1");
    expect(server.session.size).toBe(0);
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
