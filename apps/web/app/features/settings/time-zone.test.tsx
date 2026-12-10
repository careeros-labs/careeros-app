import type { MeOut, MeUpdateIn } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { TimeZoneSection } from "./time-zone";

const RAVI: MeOut = {
  id: "0193b0a0-0000-7000-8000-000000000001",
  email: "ravi@example.com",
  name: "Ravi",
  role: "member",
  workspace_id: "0193b0a0-0000-7000-8000-000000000002",
  flags: { jobs: true, tracker: true, profile: true },
  needs_acceptance: false,
  timezone: null,
  locale: "en-US",
  currency: "USD",
};

function withZone(timezone: string | null) {
  const sent: MeUpdateIn[] = [];
  let me = { ...RAVI, timezone };
  server.use(
    http.get("/api/v1/me", () => HttpResponse.json(me)),
    http.patch("/api/v1/me", async ({ request }) => {
      const body = (await request.json()) as MeUpdateIn;
      sent.push(body);
      // A field left out keeps its value (one PATCH /me for time zone, locale and currency).
      if ("timezone" in body) me = { ...me, timezone: body.timezone ?? null };
      return HttpResponse.json(me);
    }),
  );
  return sent;
}

async function open() {
  renderScreens({ "/settings": TimeZoneSection }, "/settings");
  return screen.findByRole("region", { name: "Time zone" });
}

afterEach(() => vi.restoreAllMocks());

describe("Time zone", () => {
  it("shows the saved zone and no prompt", async () => {
    withZone("Asia/Kolkata");
    const section = await open();
    const select = await within(section).findByRole("combobox", { name: "Time zone" });
    expect(within(section).getByDisplayValue("Asia/Kolkata")).toBe(select);
    expect(section.textContent).not.toMatch(/count in UTC/);
  });

  it("asks gently when no zone is set yet", async () => {
    withZone(null);
    const section = await open();
    expect(await within(section).findByText(/Until then, days count in UTC/)).toBeTruthy();
    const select = within(section).getByRole<HTMLSelectElement>("combobox", { name: "Time zone" });
    expect(select.value).toBe("");
  });

  it("saves the chosen zone", async () => {
    const sent = withZone(null);
    const section = await open();
    const select = await within(section).findByRole("combobox", { name: "Time zone" });
    fireEvent.change(select, { target: { value: "America/Chicago" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save" }));

    expect(await within(section).findByText("Saved.")).toBeTruthy();
    expect(sent).toEqual([{ timezone: "America/Chicago" }]);
    expect(section.textContent).not.toMatch(/count in UTC/);
  });

  it("saves the browser's zone in one click", async () => {
    const real = Intl.DateTimeFormat().resolvedOptions();
    vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
      ...real,
      timeZone: "Europe/London",
    });
    const sent = withZone(null);
    const section = await open();
    const button = await within(section).findByRole("button", {
      name: "Use my browser's time zone (Europe/London)",
    });
    fireEvent.click(button);

    expect(await within(section).findByText("Saved.")).toBeTruthy();
    expect(sent).toEqual([{ timezone: "Europe/London" }]);
    expect(await within(section).findByDisplayValue("Europe/London")).toBeTruthy();
  });

  it("says so when the zone could not be saved", async () => {
    withZone(null);
    server.use(
      http.patch("/api/v1/me", () =>
        HttpResponse.json({ error: { code: "validation_failed", message: "" } }, { status: 422 }),
      ),
    );
    const section = await open();
    const select = await within(section).findByRole("combobox", { name: "Time zone" });
    fireEvent.change(select, { target: { value: "Asia/Kolkata" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save" }));

    expect(await within(section).findByText("Could not save. Try again.")).toBeTruthy();
  });
});
