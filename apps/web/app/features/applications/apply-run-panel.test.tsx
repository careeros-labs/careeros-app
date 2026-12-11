import type { ApplyRunOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { applicationPage, makeApplication } from "../../mocks/applications";
import { renderScreens, server } from "../../mocks/test-server";
import { ApplicationsPage } from "./applications-page";

// Fictional data only.
const application = makeApplication({ stage: "saved" });
const REASON = "The browser helper fills the form; you press Submit.";

function makeRun(overrides: Partial<ApplyRunOut> = {}): ApplyRunOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000a1",
    application_id: application.id,
    job_id: application.job.id,
    state: "needs_person",
    reason: REASON,
    started_at: "2026-12-11T09:00:00Z",
    finished_at: null,
    proof_text: null,
    proof_url: null,
    failure_reason: null,
    ...overrides,
  };
}

async function openPanel(runs: ApplyRunOut[]) {
  server.use(
    http.get("/api/v1/applications", () => HttpResponse.json(applicationPage([application]))),
    http.get("/api/v1/applications/:id/runs", () => HttpResponse.json({ items: runs })),
    http.get("/api/v1/applications/:id/timeline", () => HttpResponse.json({ items: [] })),
  );
  renderScreens({ "/applications": ApplicationsPage }, "/applications?view=table");
  fireEvent.click(await screen.findByRole("link", { name: "Open Senior Data Engineer" }));
  return screen.findByRole("region", { name: "Apply run" });
}

describe("Apply run on an application", () => {
  it("starts a run on a click, and says nothing is sent for you", async () => {
    let started = 0;
    const panel = await openPanel([]);
    server.use(
      http.post("/api/v1/applications/:id/runs", async ({ request }) => {
        expect(await request.json()).toEqual({ start_now: true });
        started += 1;
        return HttpResponse.json(makeRun(), { status: 202 });
      }),
    );
    expect(within(panel).getByText(/Nothing is sent for you/)).toBeTruthy();
    expect(started).toBe(0);
    fireEvent.click(within(panel).getByRole("button", { name: "Start a run" }));
    await waitFor(() => expect(started).toBe(1));
  });

  it("says so when you already applied to this job", async () => {
    const panel = await openPanel([]);
    server.use(
      http.post("/api/v1/applications/:id/runs", () =>
        HttpResponse.json(
          {
            error: {
              code: "already_applied",
              message: "x",
              details: { application_id: "0193b0a0-0000-7000-8000-0000000000b2" },
              request_id: "req_1",
            },
          },
          { status: 409 },
        ),
      ),
    );
    fireEvent.click(within(panel).getByRole("button", { name: "Start a run" }));
    expect((await within(panel).findByRole("alert")).textContent).toMatch(/already applied/i);
  });

  it("shows a waiting run in plain words with the reason, and sends the proof on submitted", async () => {
    let body: unknown = null;
    const panel = await openPanel([makeRun()]);
    server.use(
      http.post("/api/v1/runs/:id/submitted", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(makeRun({ state: "submitted" }));
      }),
    );
    expect(within(panel).getByText("Waiting for you")).toBeTruthy();
    expect(within(panel).getByText(new RegExp(REASON))).toBeTruthy();
    fireEvent.change(within(panel).getByLabelText(/Confirmation text/), {
      target: { value: "Ref 4471" },
    });
    fireEvent.click(within(panel).getByRole("button", { name: "I submitted it" }));
    await waitFor(() => expect(body).toEqual({ proof_text: "Ref 4471" }));
  });

  it("cancels an open run", async () => {
    let cancelled = 0;
    const panel = await openPanel([makeRun()]);
    server.use(
      http.post("/api/v1/runs/:id/cancel", () => {
        cancelled += 1;
        return HttpResponse.json(makeRun({ state: "cancelled" }));
      }),
    );
    fireEvent.click(within(panel).getByRole("button", { name: "Cancel run" }));
    await waitFor(() => expect(cancelled).toBe(1));
  });

  it("a finished run shows its word and lets the person start a new one", async () => {
    const panel = await openPanel([makeRun({ state: "cancelled", reason: null })]);
    expect(within(panel).getByText("Cancelled")).toBeTruthy();
    expect(within(panel).getByRole("button", { name: "Start a run" })).toBeTruthy();
  });
});
