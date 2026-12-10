import type { ExportOut } from "@careeros/api-client";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { ExportData } from "./export-data";

const ID = "0193b0a0-0000-7000-8000-0000000000c1";
const job = (overrides: Partial<ExportOut> = {}): ExportOut => ({
  id: ID,
  status: "preparing",
  requested_at: "2026-12-09T10:00:00Z",
  ready_at: null,
  expires_at: null,
  ...overrides,
});
const READY = job({
  status: "ready",
  ready_at: "2026-12-09T10:01:00Z",
  expires_at: "2026-12-10T10:01:00Z",
});
const fail = (status: number, code: string) =>
  HttpResponse.json({ error: { code, message: "" } }, { status });

/** POST answers `started`; each GET answers the next of `answers` (the last one repeats). */
function api(started: () => Response, ...answers: ExportOut[]) {
  let asked = 0;
  server.use(
    http.post("/api/v1/me/export", started),
    http.get("/api/v1/me/exports/:id", () => {
      asked += 1;
      return HttpResponse.json(answers[Math.min(asked, answers.length) - 1]);
    }),
  );
  return () => asked;
}

async function startExport() {
  renderScreens({ "/settings": ExportData, "/sign-in": () => <h1>Sign in</h1> }, "/settings");
  fireEvent.click(await screen.findByRole("button", { name: "Export all my data" }));
  // The other status on the page is the test's own Address.
  return screen.getAllByRole("status").find((s) => s.getAttribute("aria-label") !== "Address")!;
}

afterEach(() => vi.useRealTimers());

describe("Export all my data", () => {
  it("prepares the file, checks again, then offers the download for 24 hours", async () => {
    // The page checks every 2 s; a fake clock moves time on, so the test never waits for it.
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const asked = api(() => HttpResponse.json(job(), { status: 202 }), job(), READY);
    const status = await startExport();

    expect(await within(status).findByText(/Preparing your file/)).toBeTruthy();
    expect(
      screen.getByRole<HTMLButtonElement>("button", { name: "Export all my data" }).disabled,
    ).toBe(true);
    await act(() => vi.advanceTimersByTimeAsync(2000));
    const link = await screen.findByRole("link", { name: "Download my data (JSON)" });
    expect(link.getAttribute("href")).toBe(`/api/v1/me/exports/${ID}/file`);
    expect(link.hasAttribute("download")).toBe(true);
    expect(status.textContent).toMatch(/Your file is ready/);
    expect(screen.getByText(/The link works for 24 hours, until/)).toBeTruthy();
    const checks = asked();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(asked()).toBe(checks); // no more checks once the file is ready
  });

  it("says so when the file expired", async () => {
    api(() => HttpResponse.json(job(), { status: 202 }), job({ status: "expired" }));
    const status = await startExport();
    expect(await within(status).findByText(/has expired. Export again/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Download/ })).toBeNull();
  });

  it("says so when preparing the file failed", async () => {
    api(() => HttpResponse.json(job(), { status: 202 }), job({ status: "failed" }));
    const status = await startExport();
    expect(await within(status).findByText(/Something went wrong/)).toBeTruthy();
    expect(
      screen.getByRole<HTMLButtonElement>("button", { name: "Export all my data" }).disabled,
    ).toBe(false);
  });

  it("asks to try again later after too many exports", async () => {
    api(() => fail(429, "rate_limited"));
    const status = await startExport();
    expect(await within(status).findByText(/Try again later/)).toBeTruthy();
  });

  it("asks for a fresh sign-in when the last one is too old", async () => {
    let signedOut = false;
    api(() => fail(403, "reauth_required"));
    server.use(
      http.post("/auth/logout", () => {
        signedOut = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await startExport();
    fireEvent.click(await screen.findByRole("button", { name: "Sign in again" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeTruthy();
    await waitFor(() => expect(signedOut).toBe(true));
  });

  it("says when checking on the file failed, with Try again", async () => {
    server.use(
      http.post("/api/v1/me/export", () => HttpResponse.json(job(), { status: 202 })),
      http.get("/api/v1/me/exports/:id", () => fail(500, "internal_error")),
    );
    await startExport();
    expect(await screen.findByText("Could not check on your file.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
