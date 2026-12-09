import { afterEach, describe, expect, it } from "vitest";
import { authReply, getAccessToken, signIn, signOut } from "./auth";

const EXTENSION_ID = "careeros-test-id";
const popup = { id: EXTENSION_ID };
const contentScript = { id: EXTENSION_ID, tab: { id: 7 } };

afterEach(() => signOut());

describe("sign-in (fake until the backend's OAuth lands)", () => {
  it("holds a token after sign-in and forgets it on sign-out", async () => {
    expect(getAccessToken()).toBeNull();
    await signIn();
    expect(getAccessToken()).toEqual(expect.any(String));
    signOut();
    expect(getAccessToken()).toBeNull();
  });

  it("tells the popup only whether the user is signed in, never the token", async () => {
    const reply = await authReply({ type: "sign-in" }, popup, EXTENSION_ID);
    expect(reply).toEqual({ signedIn: true });
    expect(JSON.stringify(reply)).not.toContain(getAccessToken() ?? "missing");
  });

  it("ignores content scripts, other extensions and unknown messages", async () => {
    await expect(authReply({ type: "auth-status" }, contentScript, EXTENSION_ID)).resolves.toBe(
      undefined,
    );
    await expect(authReply({ type: "auth-status" }, { id: "other" }, EXTENSION_ID)).resolves.toBe(
      undefined,
    );
    await expect(authReply({ type: "token" }, popup, EXTENSION_ID)).resolves.toBe(undefined);
    await expect(authReply({ type: "toString" }, popup, EXTENSION_ID)).resolves.toBe(undefined);
  });
});
