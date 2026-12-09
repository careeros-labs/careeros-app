// Test helper only: checks a DPoP proof the way the CareerOS API does. Nothing in entrypoints/
// imports it. Replay (a jti seen before) is the caller's job.
import { codeChallengeS256 } from "./pkce";

/** base64url to bytes; atob accepts the missing padding. Works on Node 24, unlike fromBase64. */
export const fromBase64Url = (text: string) =>
  Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const json = (text: string): Record<string, unknown> =>
  JSON.parse(new TextDecoder().decode(fromBase64Url(text))) as Record<string, unknown>;

export type CheckedProof = {
  /** The public key's x and y: the same key gives the same value. */
  key: string;
  header: Record<string, unknown>;
  claims: Record<string, unknown>;
};

/** The proof's parts when it is good for this method, address and access token; else null. */
export const checkProof = (
  proof: string | null,
  method: string,
  url: string,
  accessToken?: string,
): Promise<CheckedProof | null> => check(proof, method, url, accessToken).catch(() => null);

async function check(
  proof: string | null,
  method: string,
  url: string,
  accessToken?: string,
): Promise<CheckedProof | null> {
  const [head = "", body = "", signature = "", ...rest] = (proof ?? "").split(".");
  if (rest.length || !signature) return null;
  const header = json(head);
  const claims = json(body);
  const jwk = header["jwk"] as JsonWebKey | undefined;
  if (header["typ"] !== "dpop+jwt" || header["alg"] !== "ES256" || !jwk || "d" in jwk) return null;
  if (jwk.kty !== "EC" || jwk.crv !== "P-256") return null;
  const key = await crypto.subtle.importKey(
    "jwk",
    jwk,
    { name: "ECDSA", namedCurve: "P-256" },
    true,
    ["verify"],
  );
  const raw = fromBase64Url(signature);
  // JWS ES256 is r||s, 32 bytes each; a DER signature (about 70 bytes) is refused.
  const signed =
    raw.length === 64 &&
    (await crypto.subtle.verify(
      { name: "ECDSA", hash: "SHA-256" },
      key,
      raw,
      new TextEncoder().encode(`${head}.${body}`),
    ));
  const iat = claims["iat"];
  const good =
    signed &&
    typeof claims["jti"] === "string" &&
    fromBase64Url(claims["jti"]).length >= 16 &&
    claims["htm"] === method &&
    claims["htu"] === url.split(/[?#]/)[0] &&
    Number.isInteger(iat) &&
    Math.abs(Math.floor(Date.now() / 1000) - Number(iat)) <= 300 &&
    claims["ath"] ===
      (accessToken === undefined ? undefined : await codeChallengeS256(accessToken));
  return good ? { key: `${jwk.x}.${jwk.y}`, header, claims } : null;
}
