import type { MeOut, SourceIn } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { SOURCES, SUGGESTIONS, SYSTEM_HEALTH } from "../../mocks/sources";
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

function openAsAdmin() {
  server.use(
    http.get("/api/v1/me", () => HttpResponse.json(lina)),
    http.get("/api/v1/sources/health", () => HttpResponse.json(SOURCES)),
    http.get("/api/v1/admin/health", () => HttpResponse.json(SYSTEM_HEALTH)),
  );
  renderScreens({ "/settings": Settings }, "/settings");
}

const suggested = () => screen.findByRole("region", { name: "Suggested boards" });

describe("Suggested boards", () => {
  it("shows each board with its evidence; private saves only as a number", async () => {
    server.use(http.get("/api/v1/admin/sources/suggestions", () => HttpResponse.json(SUGGESTIONS)));
    openAsAdmin();
    const items = await within(await suggested()).findAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]!.textContent).toMatch(
      /Samlabs.*lever.*5 jobs link here: 2 public, 3 saved by people \(not shown\)/,
    );
    expect(within(items[0]!).getByRole("link", { name: "Data Analyst (Contract)" })).toBeTruthy();
    expect(items[1]!.textContent).toMatch(/1 job links here: 1 public\.\s*For example/);
  });

  it("adds a suggested board through the normal add, with the guessed name", async () => {
    let sent: SourceIn | undefined;
    let left = SUGGESTIONS;
    server.use(
      http.get("/api/v1/admin/sources/suggestions", () => HttpResponse.json(left)),
      http.post("/api/v1/admin/sources", async ({ request }) => {
        sent = (await request.json()) as SourceIn;
        left = SUGGESTIONS.slice(1);
        return HttpResponse.json(SOURCES[0], { status: 201 });
      }),
    );
    openAsAdmin();
    const section = await suggested();
    fireEvent.click(await within(section).findByRole("button", { name: "Add Samlabs" }));
    await expect.poll(() => within(section).queryAllByRole("listitem").length).toBe(1);
    expect(sent).toEqual({
      url: "https://jobs.lever.co/samlabs",
      company: "Samlabs",
      tier: "normal",
    });
  });

  it("dismisses a suggestion for the whole team", async () => {
    let dismissed: unknown;
    let left = SUGGESTIONS;
    server.use(
      http.get("/api/v1/admin/sources/suggestions", () => HttpResponse.json(left)),
      http.post("/api/v1/admin/sources/suggestions/dismiss", async ({ request }) => {
        dismissed = await request.json();
        left = SUGGESTIONS.slice(0, 1);
        return new HttpResponse(null, { status: 204 });
      }),
    );
    openAsAdmin();
    const section = await suggested();
    fireEvent.click(await within(section).findByRole("button", { name: "Dismiss Priya" }));
    await expect.poll(() => within(section).queryAllByRole("listitem").length).toBe(1);
    expect(dismissed).toEqual({ url: "https://priya.wd5.myworkdayjobs.com/External" });
  });

  it("says so when an action fails", async () => {
    server.use(
      http.get("/api/v1/admin/sources/suggestions", () => HttpResponse.json(SUGGESTIONS)),
      http.post("/api/v1/admin/sources/suggestions/dismiss", () =>
        HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 }),
      ),
    );
    openAsAdmin();
    const section = await suggested();
    fireEvent.click(await within(section).findByRole("button", { name: "Dismiss Priya" }));
    expect((await within(section).findByRole("alert")).textContent).toBe(
      "That did not work. Try again.",
    );
  });

  it("explains an empty list", async () => {
    server.use(http.get("/api/v1/admin/sources/suggestions", () => HttpResponse.json([])));
    openAsAdmin();
    expect(await within(await suggested()).findByText(/No suggestions right now/)).toBeTruthy();
  });

  it("says so when the list cannot be loaded, with Try again", async () => {
    server.use(
      http.get("/api/v1/admin/sources/suggestions", () =>
        HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 }),
      ),
    );
    openAsAdmin();
    const section = await suggested();
    expect(await within(section).findByText(/Suggestions could not be loaded/)).toBeTruthy();
    expect(within(section).getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("shows a loading line first", async () => {
    server.use(http.get("/api/v1/admin/sources/suggestions", () => new Promise<never>(() => {})));
    openAsAdmin();
    expect(within(await suggested()).getByText("Loading suggestions…")).toBeTruthy();
  });

  it("is not there for someone who is not an admin", async () => {
    server.use(http.get("/api/v1/sources/health", () => HttpResponse.json(SOURCES)));
    renderScreens({ "/settings": Settings }, "/settings");
    await screen.findByText(/3 boards/);
    expect(screen.queryByRole("region", { name: "Suggested boards" })).toBeNull();
  });
});
