import { describe, expect, it } from "vitest";
import { createKeyPair, dpopProof } from "./dpop";
import { checkProof } from "./dpop-check";

const TOKEN_URL = "http://localhost:8000/oauth/token";
const decode = (part: string | undefined) =>
  JSON.parse(
    new TextDecoder().decode(Uint8Array.fromBase64(part ?? "", { alphabet: "base64url" })),
  );

describe("DPoP proofs", () => {
  it("makes a key pair whose private half can never be read out", async () => {
    const keys = await createKeyPair();
    expect(keys.privateKey.extractable).toBe(false);
    await expect(crypto.subtle.exportKey("jwk", keys.privateKey)).rejects.toThrow(
      "not extractable",
    );
    // A worker restart keeps the key through IndexedDB, which stores a structured clone.
    expect(structuredClone(keys).privateKey.extractable).toBe(false);
  });

  it("has the dpop+jwt header with only the public key, and the claims for one request", async () => {
    const keys = await createKeyPair();
    const [head, body] = (await dpopProof(keys, "POST", TOKEN_URL)).split(".");
    const header = decode(head);
    expect(header).toEqual({
      typ: "dpop+jwt",
      alg: "ES256",
      jwk: { kty: "EC", crv: "P-256", x: expect.any(String), y: expect.any(String) },
    });
    const claims = decode(body);
    expect(Object.keys(claims).sort()).toEqual(["htm", "htu", "iat", "jti"]);
    expect(claims).toMatchObject({ htm: "POST", htu: TOKEN_URL });
    expect(claims.jti).toMatch(/^[A-Za-z0-9_-]{22,}$/);
    expect(Math.abs(claims.iat - Date.now() / 1000)).toBeLessThan(2);
  });

  it("is signed as JWS ES256 wants: raw r||s, 64 bytes, checked with the public JWK", async () => {
    const keys = await createKeyPair();
    const proof = await dpopProof(keys, "POST", TOKEN_URL);
    const [head, body, signature] = proof.split(".");
    const raw = Uint8Array.fromBase64(signature ?? "", { alphabet: "base64url" });
    expect(raw).toHaveLength(64);
    const jwk = decode(head).jwk;
    const key = await crypto.subtle.importKey(
      "jwk",
      jwk,
      { name: "ECDSA", namedCurve: "P-256" },
      true,
      ["verify"],
    );
    const input = new TextEncoder().encode(`${head}.${body}`);
    const verify = { name: "ECDSA", hash: "SHA-256" };
    await expect(crypto.subtle.verify(verify, key, raw, input)).resolves.toBe(true);
    // The same check fails for a changed proof.
    const changed = new TextEncoder().encode(`${head}.${body}x`);
    await expect(crypto.subtle.verify(verify, key, raw, changed)).resolves.toBe(false);
    await expect(checkProof(proof, "POST", TOKEN_URL)).resolves.not.toBe(null);
  });

  it("names the address without its query or fragment", async () => {
    const keys = await createKeyPair();
    const proof = await dpopProof(keys, "GET", "http://localhost:8000/api/v1/me?a=1#top");
    expect(decode(proof.split(".")[1]).htu).toBe("http://localhost:8000/api/v1/me");
  });

  it("adds ath, the base64url SHA-256 of the access token, on API calls", async () => {
    const keys = await createKeyPair();
    const proof = await dpopProof(keys, "GET", "http://localhost:8000/api/v1/me", "access-1");
    // SHA-256("access-1"), worked out separately with: printf access-1 | openssl sha256 -binary | base64 (then base64url)
    expect(decode(proof.split(".")[1]).ath).toBe("9MKET0Y7WpOlF96BtnoJyLnXlpe9Pn5RReIOHKIBPAY");
    const url = "http://localhost:8000/api/v1/me";
    await expect(checkProof(proof, "GET", url, "access-1")).resolves.not.toBe(null);
    await expect(checkProof(proof, "GET", url, "access-2")).resolves.toBe(null);
    await expect(checkProof(proof, "POST", url, "access-1")).resolves.toBe(null);
  });

  it("is never the same twice: a new jti for every request", async () => {
    const keys = await createKeyPair();
    const jtis = new Set<string>();
    for (let i = 0; i < 5; i += 1) {
      jtis.add(decode((await dpopProof(keys, "POST", TOKEN_URL)).split(".")[1]).jti);
    }
    expect(jtis.size).toBe(5);
  });
});
