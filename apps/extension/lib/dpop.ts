/*
 * DPoP (RFC 9449): each token request and API call carries a fresh proof, a small JWT signed by a
 * key pair this extension made. The server binds the sign-in to that key, so a copied token is
 * useless without it. The private key is made non-extractable: no code, ours included, can read
 * it out; it can only sign.
 */
import { base64Url, codeChallengeS256 } from "./pkce";

/** Where the key pair is kept between worker restarts. */
export type KeyStore = {
  get(): Promise<CryptoKeyPair | undefined>;
  set(keys: CryptoKeyPair): Promise<void>;
  remove(): Promise<void>;
};

export const createKeyPair = () =>
  crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, false, ["sign", "verify"]);

const part = (value: object) => base64Url(new TextEncoder().encode(JSON.stringify(value)));

/** A proof for one request; give `accessToken` on API calls (it adds ath). Never reuse one. */
export async function dpopProof(
  keys: CryptoKeyPair,
  method: string,
  url: string,
  accessToken?: string,
): Promise<string> {
  const { kty, crv, x, y } = await crypto.subtle.exportKey("jwk", keys.publicKey);
  const claims = {
    jti: base64Url(crypto.getRandomValues(new Uint8Array(16))),
    htm: method,
    htu: url.split(/[?#]/)[0],
    iat: Math.floor(Date.now() / 1000),
    // ath is base64url(SHA-256(token)): the same hash as a PKCE S256 challenge.
    ...(accessToken === undefined ? {} : { ath: await codeChallengeS256(accessToken) }),
  };
  const input = `${part({ typ: "dpop+jwt", alg: "ES256", jwk: { kty, crv, x, y } })}.${part(claims)}`;
  // WebCrypto's ECDSA signature is already raw r||s (64 bytes), the form JWS ES256 uses.
  const signature = await crypto.subtle.sign(
    { name: "ECDSA", hash: "SHA-256" },
    keys.privateKey,
    new TextEncoder().encode(input),
  );
  return `${input}.${base64Url(new Uint8Array(signature))}`;
}

const DB = "careeros";
const KEYS = "keys";
const KEY_ID = "dpop";

/**
 * The key pair in IndexedDB, so a stopped worker keeps its sign-in. IndexedDB stores a structured
 * clone of the CryptoKey, which stays non-extractable.
 */
export function indexedDbKeys(): KeyStore {
  const open = () =>
    new Promise<IDBDatabase>((resolve, reject) => {
      const request = indexedDB.open(DB, 1);
      request.onupgradeneeded = () => request.result.createObjectStore(KEYS);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  async function act(mode: IDBTransactionMode, step: (store: IDBObjectStore) => IDBRequest) {
    const db = await open();
    try {
      return await new Promise<unknown>((resolve, reject) => {
        const done = db.transaction(KEYS, mode);
        const request = step(done.objectStore(KEYS));
        done.oncomplete = () => resolve(request.result);
        done.onerror = done.onabort = () => reject(done.error);
      });
    } finally {
      db.close();
    }
  }
  return {
    get: async () => {
      const found = await act("readonly", (store) => store.get(KEY_ID));
      const keys = found as Partial<CryptoKeyPair> | undefined;
      return keys?.privateKey instanceof CryptoKey && keys.publicKey instanceof CryptoKey
        ? { privateKey: keys.privateKey, publicKey: keys.publicKey }
        : undefined;
    },
    set: async (keys) => void (await act("readwrite", (store) => store.put(keys, KEY_ID))),
    remove: async () => void (await act("readwrite", (store) => store.delete(KEY_ID))),
  };
}
