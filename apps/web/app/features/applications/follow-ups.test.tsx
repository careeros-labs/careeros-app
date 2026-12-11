import type { ApplicationUpdateIn } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, delay, http } from "msw";
import { describe, expect, it } from "vitest";

import { applicationPage, makeApplication } from "../../mocks/applications";
import { renderScreens, server } from "../../mocks/test-server";
import { makeFollowUp } from "../../mocks/timeline";
import { ApplicationsPage } from "./applications-page";

const application = makeApplication({ stage: "applied" });
const CALM_LINE = "Silence or a no is normal, not a verdict. Many good applications get no answer.";
const DAY_MS = 86_400_000;
// Relative to the real clock, so the 14-day line stays where the test puts it on any date.
const quietFor = (days: number) => new Date(Date.now() - days * DAY_MS).toISOString();
const failure = () =>
  HttpResponse.json({ error: { code: "internal_error", message: "" } }, { status: 500 });

function api() {
  server.use(
    http.get("/api/v1/applications", () => HttpResponse.json(applicationPage([application]))),
  );
}

describe("Follow-ups on Applications", () => {
  it("lists what needs a follow-up and what looks like no reply, and moves only on a click", async () => {
    api();
    const ghosted = makeFollowUp({
      application_id: "0193b0a0-0000-7000-8000-0000000000f2",
      reason: "maybe_ghosted",
      stage: "screening",
      last_activity_at: "2026-11-01T09:00:00Z",
      job: { ...makeFollowUp().job, id: "j2", title: "Data Analyst", company_name: "Example Bank" },
    });
    const sent: { ifMatch: string | null; body: ApplicationUpdateIn }[] = [];
    server.use(
      http.get("/api/v1/follow-ups", () => HttpResponse.json({ items: [makeFollowUp(), ghosted] })),
      // Listed before ":id", which would also match "views".
      http.get("/api/v1/applications/views", () => HttpResponse.json([])),
      http.get("/api/v1/applications/:id", ({ params }) =>
        HttpResponse.json(
          makeApplication({ id: String(params.id), stage: "screening", version: 7 }),
        ),
      ),
      http.patch("/api/v1/applications/:id", async ({ request, params }) => {
        const body = (await request.json()) as ApplicationUpdateIn;
        sent.push({ ifMatch: request.headers.get("If-Match"), body });
        return HttpResponse.json(
          makeApplication({ id: String(params.id), stage: body.stage, version: 8 }),
        );
      }),
    );
    renderScreens({ "/applications": ApplicationsPage }, "/applications");

    const block = await screen.findByRole("region", { name: "Follow-ups (2)" });
    const items = await within(block).findAllByRole("listitem");
    expect(items[0]?.textContent).toContain("Senior Data Engineer");
    expect(items[0]?.textContent).toContain("Time to follow up");
    expect(items[1]?.textContent).toContain("Looks like no reply is coming");
    expect(within(items[0]!).queryByRole("button", { name: /No reply/ })).toBeNull();
    expect(within(block).getByText(CALM_LINE)).toBeTruthy();
    expect(within(block).getByRole("link", { name: "Find the next good match" })).toBeTruthy();
    expect(sent).toHaveLength(0);
    // The row below the panel never repeats the date: it points up and gives the stage fact.
    const row = within(screen.getByRole("region", { name: "Applied" })).getByRole("listitem");
    expect(row.textContent).toContain("Next: See Follow-ups above · Applied");
    expect(row.textContent).not.toContain("No reply since");

    fireEvent.click(
      within(items[1]!).getByRole("button", { name: "Move to No reply: Data Analyst" }),
    );

    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toEqual({ ifMatch: '"7"', body: { stage: "ghosted" } });
    expect(await screen.findByText("Moved to No reply")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Undo" })).toBeTruthy();
  });

  it("on a phone the panel is folded into the menu, so the row keeps its full line", async () => {
    api();
    server.use(
      http.get("/api/v1/follow-ups", () => HttpResponse.json({ items: [makeFollowUp()] })),
      http.get("/api/v1/applications/views", () => HttpResponse.json([])),
    );
    const real = window.matchMedia;
    window.matchMedia = (query: string) =>
      Object.defineProperty(real.call(window, query), "matches", { value: false });
    try {
      renderScreens({ "/applications": ApplicationsPage }, "/applications");
      const row = within(await screen.findByRole("region", { name: "Applied" })).getByRole(
        "listitem",
      );
      await waitFor(() => expect(row.textContent).toContain("No reply since"));
      expect(row.textContent).not.toContain("See Follow-ups above");
    } finally {
      window.matchMedia = real;
    }
  });

  it("shows the calm line only when something went quiet, not for a plain follow-up", async () => {
    api();
    server.use(
      http.get("/api/v1/follow-ups", () =>
        HttpResponse.json({ items: [makeFollowUp({ last_activity_at: quietFor(8) })] }),
      ),
    );
    renderScreens({ "/applications": ApplicationsPage }, "/applications");

    const block = await screen.findByRole("region", { name: "Follow-ups (1)" });
    expect(within(block).queryByText(CALM_LINE)).toBeNull();
    expect(within(block).queryByText("No reply (normal)")).toBeNull();
  });

  it("calls 14 quiet days no reply (normal), with the calm line and its next step", async () => {
    api();
    const thirteen = makeFollowUp({ last_activity_at: quietFor(13) });
    const fourteen = makeFollowUp({
      application_id: "0193b0a0-0000-7000-8000-0000000000f3",
      last_activity_at: quietFor(14),
      job: { ...makeFollowUp().job, id: "j3", title: "Data Analyst" },
    });
    server.use(
      http.get("/api/v1/follow-ups", () => HttpResponse.json({ items: [thirteen, fourteen] })),
    );
    renderScreens({ "/applications": ApplicationsPage }, "/applications");

    const block = await screen.findByRole("region", { name: "Follow-ups (2)" });
    const items = within(block).getAllByRole("listitem");
    expect(within(items[0]!).queryByText("No reply (normal)")).toBeNull();
    expect(within(items[1]!).getByText("No reply (normal)")).toBeTruthy();
    expect(within(items[1]!).getByText(/Time to follow up/)).toBeTruthy();
    expect(within(block).getByText(CALM_LINE)).toBeTruthy();
    expect(within(block).getByRole("link", { name: "Find the next good match" })).toBeTruthy();
  });

  it("never claims an interview or reply rate next to a no or a silence", async () => {
    server.use(
      http.get("/api/v1/applications", () =>
        HttpResponse.json(
          applicationPage([
            makeApplication({ stage: "rejected" }),
            makeApplication({ id: "0193b0a0-0000-7000-8000-0000000000f4", stage: "ghosted" }),
          ]),
        ),
      ),
      http.get("/api/v1/follow-ups", () =>
        HttpResponse.json({
          items: [makeFollowUp({ reason: "maybe_ghosted", last_activity_at: quietFor(30) })],
        }),
      ),
    );
    renderScreens({ "/applications": ApplicationsPage }, "/applications");

    await screen.findByRole("region", { name: "Follow-ups (1)" });
    expect(await screen.findAllByText(CALM_LINE)).toHaveLength(2);
    const shown = document.body.textContent ?? "";
    expect(shown).not.toMatch(/per 100|%|interviews per/i);
  });

  it("says calmly when no follow-ups are due", async () => {
    api();
    renderScreens({ "/applications": ApplicationsPage }, "/applications");
    expect(await screen.findByText("No follow-ups due.")).toBeTruthy();
  });

  it("says when the follow-ups could not be loaded", async () => {
    api();
    server.use(http.get("/api/v1/follow-ups", failure));
    renderScreens({ "/applications": ApplicationsPage }, "/applications");
    expect(await screen.findByText("Follow-ups could not be loaded.")).toBeTruthy();
  });

  it("shows nothing while the follow-ups load", async () => {
    api();
    server.use(
      http.get("/api/v1/follow-ups", async () => {
        await delay("infinite");
        return HttpResponse.json({ items: [] });
      }),
    );
    renderScreens({ "/applications": ApplicationsPage }, "/applications?view=table");
    expect(await screen.findByRole("link", { name: "Open Senior Data Engineer" })).toBeTruthy();
    expect(screen.queryByText("No follow-ups due.")).toBeNull();
  });
});
