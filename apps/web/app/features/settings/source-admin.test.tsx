import type { MeOut, SourceHealth, SourceUpdateIn } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { SOURCES, SYSTEM_HEALTH } from "../../mocks/sources";
import { renderScreens, server } from "../../mocks/test-server";
import Settings from "../../routes/settings";

const lina: MeOut = {
  id: "0193b0a0-0000-7000-8000-00000000000a",
  email: "lina@example.com",
  name: "Lina",
  role: "admin",
  workspace_id: "0193b0a0-0000-7000-8000-00000000000b",
  flags: { jobs: true, tracker: true, profile: true },
  needs_acceptance: false,
  timezone: null,
  locale: "en-US",
  currency: "USD",
};
const [acme, bank, lakeside] = SOURCES as [SourceHealth, SourceHealth, SourceHealth];

function openAsAdmin(sources: () => SourceHealth[] = () => SOURCES) {
  server.use(
    http.get("/api/v1/me", () => HttpResponse.json(lina)),
    http.get("/api/v1/sources/health", () => HttpResponse.json(sources())),
    http.get("/api/v1/admin/health", () => HttpResponse.json(SYSTEM_HEALTH)),
  );
  renderScreens({ "/settings": Settings }, "/settings");
}

async function sourcesSection() {
  const section = await screen.findByRole("region", { name: "Job sources" });
  await within(section).findByText(/3 boards/);
  return section;
}

describe("Job sources for an admin", () => {
  it("adds a board by its link and says so", async () => {
    let sent: unknown;
    server.use(
      http.post("/api/v1/admin/sources", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(
          { ...acme, company: "Sam Labs", reader: "lever" },
          { status: 201 },
        );
      }),
    );
    openAsAdmin();
    const form = within(await sourcesSection()).getByRole("form", { name: "Add a job board" });
    fireEvent.change(within(form).getByLabelText("Company"), { target: { value: "Sam Labs" } });
    fireEvent.change(within(form).getByLabelText("Board link"), {
      target: { value: "https://jobs.lever.co/samlabs" },
    });
    fireEvent.change(within(form).getByLabelText("How often"), { target: { value: "hot" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add board" }));

    expect(await within(form).findByText("Sam Labs (lever) is in the list.")).toBeTruthy();
    expect(sent).toEqual({
      company: "Sam Labs",
      url: "https://jobs.lever.co/samlabs",
      tier: "hot",
    });
  });

  it("explains a link CareerOS cannot read", async () => {
    server.use(
      http.post("/api/v1/admin/sources", () =>
        HttpResponse.json({ error: { code: "validation_failed", message: "" } }, { status: 422 }),
      ),
    );
    openAsAdmin();
    const form = within(await sourcesSection()).getByRole("form", { name: "Add a job board" });
    fireEvent.change(within(form).getByLabelText("Company"), { target: { value: "X" } });
    fireEvent.change(within(form).getByLabelText("Board link"), {
      target: { value: "https://example.com/careers" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Add board" }));
    expect((await within(form).findByRole("alert")).textContent).toMatch(
      /cannot read that link yet.*Greenhouse, Lever/,
    );
  });

  it("checks a board now and shows the result when the read is done", async () => {
    let read = false;
    server.use(
      http.post(`/api/v1/admin/sources/${bank.id}/check`, () => {
        read = true;
        return HttpResponse.json(bank, { status: 202 });
      }),
    );
    // The list shows a newer last check once the read has happened.
    openAsAdmin(() =>
      read
        ? [
            acme,
            {
              ...bank,
              status: "ok",
              jobs: 9,
              last_error: null,
              last_checked_at: "2026-12-09T09:30:00Z",
            },
            lakeside,
          ]
        : SOURCES,
    );
    const section = await sourcesSection();
    fireEvent.click(within(section).getByRole("button", { name: "Check now for Example Bank" }));
    expect(await within(section).findByText("Read finished: 9 jobs.")).toBeTruthy();
  });

  it("shows the failure when a checked board fails again", async () => {
    let read = false;
    server.use(
      http.post(`/api/v1/admin/sources/${bank.id}/check`, () => {
        read = true;
        return HttpResponse.json(bank, { status: 202 });
      }),
    );
    openAsAdmin(() =>
      read ? [acme, { ...bank, last_checked_at: "2026-12-09T09:30:00Z" }, lakeside] : SOURCES,
    );
    const section = await sourcesSection();
    fireEvent.click(within(section).getByRole("button", { name: "Check now for Example Bank" }));
    expect(
      await within(section).findByText("Read failed: The board did not answer in time."),
    ).toBeTruthy();
  });

  it("says to wait when a board was just checked", async () => {
    server.use(
      http.post(`/api/v1/admin/sources/${acme.id}/check`, () =>
        HttpResponse.json(
          { error: { code: "rate_limited", message: "" } },
          { status: 429, headers: { "Retry-After": "40" } },
        ),
      ),
    );
    openAsAdmin();
    const section = await sourcesSection();
    fireEvent.click(within(section).getByRole("button", { name: "Check now for Acme Analytics" }));
    expect((await within(section).findByRole("alert")).textContent).toBe(
      "Checked a moment ago, or the site asked us to wait. Try again later.",
    );
  });

  it("pauses, resumes and changes how often a board is read", async () => {
    const changes: [string, SourceUpdateIn][] = [];
    server.use(
      http.patch("/api/v1/admin/sources/:id", async ({ params, request }) => {
        const change = (await request.json()) as SourceUpdateIn;
        changes.push([String(params.id), change]);
        return HttpResponse.json(acme);
      }),
    );
    openAsAdmin();
    const section = await sourcesSection();
    expect(
      within(section).queryByRole("button", { name: "Check now for Lakeside Talent Partners" }),
    ).toBeNull();
    fireEvent.click(within(section).getByRole("button", { name: "Pause Acme Analytics" }));
    fireEvent.click(
      within(section).getByRole("button", { name: "Resume Lakeside Talent Partners" }),
    );
    fireEvent.change(within(section).getByLabelText("How often to read Example Bank"), {
      target: { value: "cold" },
    });
    await within(section).findAllByRole("button", { name: /Pause|Resume/ });
    await expect.poll(() => changes.length).toBe(3);
    expect(changes).toEqual([
      [acme.id, { status: "paused" }],
      [lakeside.id, { status: "active" }],
      [bank.id, { tier: "cold" }],
    ]);
  });
});

describe("System health", () => {
  it("shows the worker, the scheduler and the queue in words", async () => {
    openAsAdmin();
    const section = await screen.findByRole("region", { name: "System health" });
    expect(await within(section).findByText(/^Running/)).toBeTruthy();
    expect(within(section).getByText(/It may have stopped/)).toBeTruthy();
    expect(within(section).getByText(/^4 waiting/)).toBeTruthy();
    expect(within(section).getByText("1 failed")).toBeTruthy();
  });

  it("says plainly when nothing has run yet", async () => {
    openAsAdmin();
    server.use(
      http.get("/api/v1/admin/health", () =>
        HttpResponse.json({
          worker_seen_at: null,
          scheduler_seen_at: null,
          tasks_waiting: 0,
          tasks_failed: 0,
          oldest_waiting_at: null,
        }),
      ),
    );
    const section = await screen.findByRole("region", { name: "System health" });
    expect(await within(section).findAllByText("Never seen. It is not running.")).toHaveLength(2);
    expect(within(section).getByText("0 waiting")).toBeTruthy();
  });

  it("says so when it cannot be loaded, with Try again", async () => {
    openAsAdmin();
    server.use(
      http.get("/api/v1/admin/health", () =>
        HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 }),
      ),
    );
    const section = await screen.findByRole("region", { name: "System health" });
    expect(await within(section).findByText(/System health could not be loaded/)).toBeTruthy();
    expect(within(section).getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("shows a loading line first", async () => {
    openAsAdmin();
    server.use(http.get("/api/v1/admin/health", () => new Promise<never>(() => {})));
    const section = await screen.findByRole("region", { name: "System health" });
    expect(within(section).getByText("Loading system health…")).toBeTruthy();
  });
});

describe("Someone who is not an admin", () => {
  it("sees no board tools and no system health", async () => {
    server.use(http.get("/api/v1/sources/health", () => HttpResponse.json(SOURCES)));
    renderScreens({ "/settings": Settings }, "/settings");
    const section = await sourcesSection();
    expect(within(section).queryByRole("form", { name: "Add a job board" })).toBeNull();
    expect(within(section).queryByRole("button", { name: /^Check now/ })).toBeNull();
    expect(screen.queryByRole("region", { name: "System health" })).toBeNull();
  });
});
