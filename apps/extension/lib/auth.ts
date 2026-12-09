/*
 * Sign-in for the background worker. Only the worker imports this; content scripts never get the token.
 * Today it is a fake. When the backend's OAuth 2.1 for extensions exists, replace signIn() with:
 *
 * 1. verifier = createCodeVerifier(); challenge = await codeChallengeS256(verifier)  (./pkce.ts)
 * 2. browser.identity.launchWebAuthFlow({ interactive: true, url:
 *      {api}/oauth/authorize?client_id=careeros-extension&response_type=code
 *        &code_challenge={challenge}&code_challenge_method=S256&scope=fill:read%20jobs:save
 *        &redirect_uri=https://<extension-id>.chromiumapp.org/ })
 *    and read `code` from the redirect URL it returns.
 * 3. POST {api}/oauth/token, form-encoded: grant_type=authorization_code, code, code_verifier,
 *    client_id=careeros-extension, redirect_uri
 *    -> { access_token, token_type: "DPoP", expires_in: 900, refresh_token, scope }
 * 4. Keep the access token in this module (or chrome.storage.session at most), never in
 *    chrome.storage.local and never in a message to a page. That step also adds the "identity"
 *    permission and the API host to the manifest.
 */

let accessToken: string | null = null;

export async function signIn(): Promise<void> {
  accessToken = "fake-token-until-backend-sign-in";
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function signOut(): void {
  accessToken = null;
}

type Sender = { id?: string; tab?: unknown };
const ACTIONS: Record<string, () => Promise<void> | void> = {
  "sign-in": signIn,
  "sign-out": signOut,
  "auth-status": () => undefined,
};

/** Answers our own popup only. The reply says whether the user is signed in, never the token. */
export async function authReply(
  message: unknown,
  sender: Sender,
  extensionId: string,
): Promise<{ signedIn: boolean } | undefined> {
  // A sender with a tab is a content script or a web page.
  if (sender.id !== extensionId || sender.tab !== undefined) return undefined;
  const type =
    typeof message === "object" && message !== null && "type" in message ? message.type : null;
  const action =
    typeof type === "string" && Object.hasOwn(ACTIONS, type) ? ACTIONS[type] : undefined;
  if (!action) return undefined;
  await action();
  return { signedIn: accessToken !== null };
}
