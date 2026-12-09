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

  it("reads the CSRF cookie again for every request, never a cached value", async () => {
    const fetchMock = stubFetch(200, {});
    const cookies = { cookie: "__Host-csrf=first" };
    vi.stubGlobal("document", cookies);
    await apiFetch("/api/v1/x", { method: "POST" });
    cookies.cookie = "__Host-csrf=second";
    await apiFetch("/api/v1/x", { method: "POST" });
    const headers = fetchMock.mock.calls.map((c) => new Headers(c[1]?.headers).get("X-CSRF-Token"));
    expect(headers).toEqual(["first", "second"]);
  });

  it("turns the error shape into an ApiError with the code", async () => {
    stubFetch(403, { error: { code: "not_eligible", message: "plain words" } });
    await expect(apiFetch("/api/v1/x")).rejects.toMatchObject({
      status: 403,
      code: "not_eligible",
    });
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
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("oops", { status: 502 })),
    );
    const error = await apiFetch("/api/v1/x").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 502, code: "unknown_error" });
  });

  it("returns undefined for an empty body, such as 202 Accepted", async () => {
    vi.stubGlobal("document", { cookie: "" });
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(null, { status: 202 })),
    );
    await expect(apiFetch("/auth/email/start", { method: "POST" })).resolves.toBeUndefined();
  });

  it("on csrf_failed asks /me for a fresh cookie and sends the write once more", async () => {
    const cookies = { cookie: "__Host-csrf=old" };
    vi.stubGlobal("document", cookies);
    const csrfFailed = { error: { code: "csrf_failed", message: "" } };
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/v1/me") {
        cookies.cookie = "__Host-csrf=new";
        return new Response(JSON.stringify({ id: "u1" }), { status: 200 });
      }
      const token = new Headers(init?.headers).get("X-CSRF-Token");
      return token === "new"
        ? new Response(JSON.stringify({ saved: true }), { status: 200 })
        : new Response(JSON.stringify(csrfFailed), { status: 403 });
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/api/v1/x", { method: "POST", body: "{}" })).resolves.toEqual({
      saved: true,
    });
    expect(fetchMock.mock.calls.map((c) => [c[0], c[1]?.method ?? "GET"])).toEqual([
      ["/api/v1/x", "POST"],
      ["/api/v1/me", "GET"],
      ["/api/v1/x", "POST"],
    ]);
    expect(fetchMock.mock.calls[2]?.[1]?.body).toBe("{}");
  });

  it("tries only once: a second csrf_failed is the answer", async () => {
    vi.stubGlobal("document", { cookie: "__Host-csrf=old" });
    const fetchMock = vi.fn(async (url: string) =>
      url === "/api/v1/me"
        ? new Response("{}", { status: 200 })
        : new Response(JSON.stringify({ error: { code: "csrf_failed", message: "" } }), {
            status: 403,
          }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/api/v1/x", { method: "PATCH" })).rejects.toMatchObject({
      status: 403,
      code: "csrf_failed",
    });
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("does not send the write again when /me fails", async () => {
    vi.stubGlobal("document", { cookie: "__Host-csrf=old" });
    const fetchMock = vi.fn(async (url: string) =>
      url === "/api/v1/me"
        ? new Response("{}", { status: 401 })
        : new Response(JSON.stringify({ error: { code: "csrf_failed", message: "" } }), {
            status: 403,
          }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/api/v1/x", { method: "POST" })).rejects.toMatchObject({
      code: "csrf_failed",
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
