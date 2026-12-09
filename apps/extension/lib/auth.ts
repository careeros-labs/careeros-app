/*
 * Sign-in for the background worker (OAuth 2.1 authorization code + PKCE). Only the worker imports
 * this. The access token lives in this module's memory only; the refresh token lives in
 * chrome.storage.session, which content scripts cannot read. Neither ever leaves the worker
 * except in a request to the API.
 */
import { codeChallengeS256, createCodeVerifier } from "./pkce";

const CLIENT_ID = "careeros-extension";
const SCOPE = "jobs:save fill:read";
const REFRESH_KEY = "refreshToken";
// Refresh this long before the access token runs out, so a request never carries a dying token.
const EARLY_MS = 60_000;

export const MESSAGES = {
  signInFirst: "Sign in to CareerOS in this browser first, then try again.",
  declined: "You chose not to connect the extension. Nothing was shared.",
  retry: "Sign-in did not finish. Please try again.",
  notCareerOS: "Sign-in answer was not from CareerOS",
  unreachable: "CareerOS could not be reached. Check your connection and try again.",
  ended: "Your sign-in has ended. Please sign in again.",
};

const busy = (seconds: number) => `CareerOS is busy. Try again in ${seconds} s.`;

/** Seconds to wait from a Retry-After header (seconds or an HTTP date): 30 when unreadable. */
export function retryAfterSeconds(value: string | null, now: number): number {
  const text = value?.trim() ?? "";
  let seconds = 30;
  if (/^\d+$/.test(text)) seconds = Number(text);
  // An HTTP date always has letters ("Wed, 09 Dec 2026 12:00:45 GMT"); Date.parse alone takes "-5".
  else if (/[a-z]/i.test(text) && !Number.isNaN(Date.parse(text)))
    seconds = Math.ceil((Date.parse(text) - now) / 1000);
  return Math.min(Math.max(seconds, 1), 300);
}

/** A problem whose message the popup can show as it is. */
export class SignInError extends Error {}

type Store = {
  get(key: string): Promise<Record<string, unknown>>;
  set(items: Record<string, unknown>): Promise<void>;
  remove(key: string): Promise<void>;
};

export type AuthDeps = {
  api: string;
  redirectUrl: string;
  launchWebAuthFlow(details: { url: string; interactive: boolean }): Promise<string | undefined>;
  session: Store;
};

type Access = { token: string; type: string; expiresAt: number };
export type AuthReply = { signedIn: boolean; email?: string; error?: string };
export type Auth = ReturnType<typeof createAuth>;

/** Reads a JSON object's fields without trusting its shape. */
export function fieldsOf(body: unknown): Map<string, unknown> {
  return new Map(typeof body === "object" && body !== null ? Object.entries(body) : []);
}

export function createAuth(deps: AuthDeps) {
  let access: Access | null = null;
  let refreshing: Promise<Access> | null = null;
  // After a 429, no refresh is sent before this time (ms); there is no automatic retry.
  let busyUntil = 0;

  const storedRefresh = async () => {
    const value = (await deps.session.get(REFRESH_KEY))[REFRESH_KEY];
    return typeof value === "string" ? value : null;
  };

  async function send(path: string, init: RequestInit): Promise<Response> {
    try {
      return await fetch(`${deps.api}${path}`, init);
    } catch {
      throw new SignInError(MESSAGES.unreachable);
    }
  }

  const postForm = (path: string, form: Record<string, string>) =>
    send(path, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams(form),
    });

  async function takeTokens(response: Response, failure: string): Promise<Access> {
    if (!response.ok)
      throw new SignInError(response.status >= 500 ? MESSAGES.unreachable : failure);
    const fields = fieldsOf(await response.json().catch(() => null));
    const token = fields.get("access_token");
    const type = fields.get("token_type");
    const life = fields.get("expires_in");
    const nextRefresh = fields.get("refresh_token");
    if (
      typeof token !== "string" ||
      !token ||
      typeof type !== "string" ||
      !/^[A-Za-z]+$/.test(type) ||
      typeof life !== "number" ||
      !(life > 0) ||
      typeof nextRefresh !== "string" ||
      !nextRefresh
    )
      throw new SignInError(failure);
    await deps.session.set({ [REFRESH_KEY]: nextRefresh });
    access = { token, type, expiresAt: Date.now() + life * 1000 };
    return access;
  }

  async function signIn(): Promise<void> {
    const verifier = createCodeVerifier();
    const state = createCodeVerifier();
    const query = new URLSearchParams({
      client_id: CLIENT_ID,
      response_type: "code",
      redirect_uri: deps.redirectUrl,
      scope: SCOPE,
      state,
      code_challenge: await codeChallengeS256(verifier),
      code_challenge_method: "S256",
    });
    let redirect: string | undefined;
    try {
      redirect = await deps.launchWebAuthFlow({
        url: `${deps.api}/oauth/authorize?${query}`,
        interactive: true,
      });
    } catch {
      // Chrome gives the same error for a closed window and for a page that never redirected,
      // which is what happens when the user is not signed in to the web app.
      throw new SignInError(MESSAGES.signInFirst);
    }
    const answer = URL.parse(redirect ?? "")?.searchParams;
    if (answer?.get("state") !== state) throw new SignInError(MESSAGES.retry);
    // Our server always names itself (RFC 9207); a missing or other issuer may be a mix-up attack.
    if (answer.get("iss") !== deps.api) throw new SignInError(MESSAGES.notCareerOS);
    if (answer.get("error") === "access_denied") throw new SignInError(MESSAGES.declined);
    const code = answer.get("code");
    if (!code) throw new SignInError(MESSAGES.retry);
    const response = await postForm("/oauth/token", {
      grant_type: "authorization_code",
      code,
      code_verifier: verifier,
      client_id: CLIENT_ID,
      redirect_uri: deps.redirectUrl,
    });
    await takeTokens(response, MESSAGES.retry);
  }

  async function refresh(): Promise<Access> {
    access = null;
    const old = await storedRefresh();
    if (!old) throw new SignInError(MESSAGES.ended);
    if (Date.now() < busyUntil)
      throw new SignInError(busy(Math.ceil((busyUntil - Date.now()) / 1000)));
    // A refresh token is good for one use, and the server ends the sign-in if it sees one twice.
    // So it is forgotten before it is sent: a lost answer means signing in again, never a resend.
    // The one exception is a 429 (below).
    await deps.session.remove(REFRESH_KEY);
    const response = await postForm("/oauth/token", {
      grant_type: "refresh_token",
      refresh_token: old,
      client_id: CLIENT_ID,
    });
    if (response.status === 429) {
      // The server answers 429 before it looks at the token, so the old one is still good.
      await deps.session.set({ [REFRESH_KEY]: old });
      const seconds = retryAfterSeconds(response.headers.get("Retry-After"), Date.now());
      busyUntil = Date.now() + seconds * 1000;
      throw new SignInError(busy(seconds));
    }
    return takeTokens(response, MESSAGES.ended);
  }

  /** Every caller that needs a refresh at the same time shares one request. */
  function refreshOnce(): Promise<Access> {
    refreshing ??= refresh().finally(() => {
      refreshing = null;
    });
    return refreshing;
  }

  const validAccess = () =>
    access && Date.now() < access.expiresAt - EARLY_MS ? Promise.resolve(access) : refreshOnce();

  const withToken = (path: string, used: Access, json: unknown) =>
    send(
      path,
      json === undefined
        ? { headers: { Authorization: `${used.type} ${used.token}` } }
        : {
            method: "POST",
            headers: {
              Authorization: `${used.type} ${used.token}`,
              "Content-Type": "application/json",
            },
            body: JSON.stringify(json),
          },
    );

  /**
   * A request to the API with the access token: a GET, or a JSON POST when `json` is given.
   * On a 401 it refreshes and tries once more; a second 401 ends the sign-in.
   */
  async function apiFetch(path: string, json?: unknown): Promise<Response> {
    const used = await validAccess();
    const first = await withToken(path, used, json);
    if (first.status !== 401) return first;
    // Another request may have refreshed already; only throw away the token that failed.
    if (access === used) access = null;
    const second = await withToken(path, await validAccess(), json);
    if (second.status !== 401) return second;
    await forget();
    throw new SignInError(MESSAGES.ended);
  }

  async function account(): Promise<AuthReply> {
    if (!access && !(await storedRefresh())) return { signedIn: false };
    const response = await apiFetch("/api/v1/me");
    const email = response.ok
      ? fieldsOf(await response.json().catch(() => null)).get("email")
      : null;
    if (typeof email !== "string") throw new SignInError(MESSAGES.unreachable);
    return { signedIn: true, email };
  }

  async function forget(): Promise<void> {
    access = null;
    await deps.session.remove(REFRESH_KEY);
  }

  async function signOut(): Promise<void> {
    // A refresh still on its way would store a new token after the sign-out.
    await refreshing?.catch(() => undefined);
    const token = (await storedRefresh()) ?? access?.token;
    await forget();
    if (token) await postForm("/oauth/revoke", { token });
  }

  const isSignedIn = async () => access !== null || (await storedRefresh()) !== null;

  return { signIn, signOut, account, apiFetch, isSignedIn };
}

export type Sender = { id?: string; url?: string };

/**
 * True for our own extension pages only (`extensionUrl` is runtime.getURL("/")). A content script
 * shares our id but its url is the web page's, so it is refused.
 */
export const isOwnPage = (sender: Sender, extensionUrl: string): boolean =>
  sender.id === new URL(extensionUrl).host && sender.url?.startsWith(extensionUrl) === true;
const ACTIONS: Record<string, (auth: Auth) => Promise<AuthReply>> = {
  "sign-in": async (auth) => {
    await auth.signIn();
    return auth.account();
  },
  "sign-out": async (auth) => {
    await auth.signOut();
    return { signedIn: false };
  },
  "auth-status": (auth) => auth.account(),
};

/** Answers our own extension pages only. The reply says who is signed in, never a token. */
export async function authReply(
  message: unknown,
  sender: Sender,
  extensionUrl: string,
  auth: Auth,
): Promise<AuthReply | undefined> {
  if (!isOwnPage(sender, extensionUrl)) return undefined;
  const type = fieldsOf(message).get("type");
  const action =
    typeof type === "string" && Object.hasOwn(ACTIONS, type) ? ACTIONS[type] : undefined;
  if (!action) return undefined;
  try {
    return await action(auth);
  } catch (error) {
    return {
      signedIn: await auth.isSignedIn(),
      error: error instanceof SignInError ? error.message : MESSAGES.retry,
    };
  }
}
