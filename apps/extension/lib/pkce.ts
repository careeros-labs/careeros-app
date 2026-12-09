// PKCE (RFC 7636): the extension proves at the token step that it started the sign-in.

export function base64Url(bytes: Uint8Array): string {
  return btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

/** 32 random bytes as base64url: a 43-character code_verifier. */
export function createCodeVerifier(bytes = crypto.getRandomValues(new Uint8Array(32))): string {
  return base64Url(bytes);
}

/** code_challenge = base64url(SHA-256(code_verifier)), sent with code_challenge_method=S256. */
export async function codeChallengeS256(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  return base64Url(new Uint8Array(digest));
}
