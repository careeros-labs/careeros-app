import { describe, expect, it } from "vitest";
import { codeChallengeS256, createCodeVerifier } from "./pkce";

// RFC 7636 Appendix B: these 32 bytes give this verifier and this S256 challenge.
const RFC_BYTES = new Uint8Array([
  116, 24, 223, 180, 151, 153, 224, 37, 79, 250, 96, 125, 216, 173, 187, 186, 22, 212, 37, 77, 105,
  214, 191, 240, 91, 88, 5, 88, 83, 132, 141, 121,
]);

describe("PKCE", () => {
  it("encodes the verifier as in RFC 7636 Appendix B", () => {
    expect(createCodeVerifier(RFC_BYTES)).toBe("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk");
  });

  it("makes the S256 challenge as in RFC 7636 Appendix B", async () => {
    await expect(codeChallengeS256("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")).resolves.toBe(
      "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
    );
  });

  it("makes a new 43-character verifier from random bytes each time", () => {
    const first = createCodeVerifier();
    expect(first).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(createCodeVerifier()).not.toBe(first);
  });
});
