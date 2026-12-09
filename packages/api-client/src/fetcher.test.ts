import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch } from "./fetcher";

afterEach(() => vi.unstubAllGlobals());

function stubFetch(status: number, body: unknown) {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("document", { cookie: "__Host-csrf=tok123" });
  return fetchMock;
}

describe("apiFetch", () => {
  it("returns the JSON body and always sends cookies", async () => {
    const fetchMock = stubFetch(200, { status: "ok" });
    await expect(apiFetch("/api/v1/health")).resolves.toEqual({ status: "ok" });
    expect(fetchMock.mock.calls[0]?.[1]).toMatchObject({ credentials: "include" });
  });

  it("adds the CSRF header on writes only", async () => {
    const fetchMock = stubFetch(200, {});
    await apiFetch("/api/v1/x", { method: "POST" });
    await apiFetch("/api/v1/x", { method: "GET" });
    const headers = fetchMock.mock.calls.map((c) => new Headers(c[1]?.headers).get("X-CSRF-Token"));
    expect(headers).toEqual(["tok123", null]);
  });

  it("turns the error shape into an ApiError with the code", async () => {
    stubFetch(403, { error: { code: "not_eligible", message: "plain words" } });
    await expect(apiFetch("/api/v1/x")).rejects.toMatchObject({ status: 403, code: "not_eligible" });
  });

  it("keeps status and code on a FastAPI default error body", async () => {
    stubFetch(404, { detail: "Not Found" });
    await expect(apiFetch("/api/v1/missing")).rejects.toMatchObject({
      status: 404,
      code: "unknown_error",
    });
  });

  it("uses unknown_error when the body is not JSON", async () => {
    vi.stubGlobal("document", { cookie: "" });
    vi.stubGlobal("fetch", vi.fn(async () => new Response("oops", { status: 502 })));
    const error = await apiFetch("/api/v1/x").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 502, code: "unknown_error" });
  });

  it("returns undefined for an empty body, such as 202 Accepted", async () => {
    vi.stubGlobal("document", { cookie: "" });
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 202 })));
    await expect(apiFetch("/auth/email/start", { method: "POST" })).resolves.toBeUndefined();
  });
});
