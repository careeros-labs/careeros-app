import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../mocks/test-server";
import { ShellClock } from "./shell-clock";

// The clock counts days in local time, so the test's dates must be local days too (a UTC day is
// tomorrow after 6 pm in Texas).
const day = (offset: number) => {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

function status(clocks: object[]) {
  server.use(
    http.get("/api/v1/me/status", () =>
      HttpResponse.json({ checked: day(-1), clocks, note: "", rules_may_have_changed: false }),
    ),
  );
}

function withWorkStatus(work_status: string) {
  server.use(
    http.get("/api/v1/profiles", () =>
      HttpResponse.json([{ id: "p1", name: "Main", is_default: true, created_at: day(-9) }]),
    ),
    http.get("/api/v1/profiles/:id/preferences", () => HttpResponse.json({ work_status })),
  );
}

const open = (path = "/") => renderScreens({ "/": ShellClock, "/jobs": ShellClock }, path);

describe("ShellClock", () => {
  it("shows nothing when there is no clock", async () => {
    status([]);
    open();
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("shows the soonest real clock, calm, with an estimate", async () => {
    status([
      { id: "a", kind: "stem_opt_end", label: "STEM OPT ends", days_left: 200, ends_on: day(200) },
      { id: "b", kind: "ead_end", label: "EAD ends", days_left: 40, ends_on: day(40) },
    ]);
    open();
    const link = await screen.findByRole("link", { name: /EAD ends: 40 days left · estimate/ });
    expect(link.getAttribute("href")).toBe("/me/status");
  });

  it("shows the H-1B grace count when the 60 days are running", async () => {
    server.use(
      http.get("/api/v1/me/status", () =>
        HttpResponse.json({
          checked: day(-1),
          clocks: [],
          note: "",
          rules_may_have_changed: false,
          h1b_grace: { ended: false, days_left: 20, total_days: 60, ends_on: day(20) },
        }),
      ),
    );
    open();
    expect(await screen.findByText("H-1B grace: 20 of 60 days left · estimate")).toBeTruthy();
  });

  it("picks the jobless-days counter when it ends before the OPT end date", async () => {
    server.use(
      http.get("/api/v1/me/status", () =>
        HttpResponse.json({
          checked: day(-1),
          clocks: [
            {
              id: "a",
              kind: "stem_opt_end",
              label: "STEM OPT ends",
              days_left: 200,
              ends_on: day(200),
            },
          ],
          note: "",
          rules_may_have_changed: false,
          unemployment: { days_left: 5, days_used: 145, limit: 150 },
        }),
      ),
    );
    open();
    expect(
      await screen.findByText("Days without a job on OPT: 5 of 150 days left · estimate"),
    ).toBeTruthy();
  });

  it("says an end date has passed instead of counting negative days", async () => {
    status([{ id: "a", kind: "ead_end", label: "EAD", days_left: -3, ends_on: "2026-12-01" }]);
    open();
    expect(await screen.findByText("EAD ended 1 Dec 2026")).toBeTruthy();
  });

  it("asks for the start date of an OPT person with no dates", async () => {
    status([]);
    withWorkStatus("opt");
    open();
    const link = await screen.findByRole("link", {
      name: "OPT clock: unknown — add your start date",
    });
    expect(link.getAttribute("href")).toBe("/me/status");
  });

  it("asks an H-1B person for the last work day", async () => {
    status([]);
    withWorkStatus("h1b");
    open();
    expect(await screen.findByText("H-1B grace: unknown — add your last work day")).toBeTruthy();
  });

  it("shows nothing for a citizen with no dates", async () => {
    status([]);
    withWorkStatus("citizen");
    open();
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("shows a contract end from Money", async () => {
    status([]);
    server.use(
      http.get("/api/v1/contracts", () =>
        HttpResponse.json({
          items: [
            { id: "c1", status: "active", client: "Acme", start_date: day(-50), end_date: day(50) },
          ],
          next_cursor: null,
        }),
      ),
    );
    open();
    expect(
      await screen.findByText(/Contract with Acme: 50 of 100 days left · estimate/),
    ).toBeTruthy();
  });

  it("says the OPT jobless limit is reached instead of 0 of 90", async () => {
    server.use(
      http.get("/api/v1/me/status", () =>
        HttpResponse.json({
          checked: day(-1),
          clocks: [],
          note: "",
          rules_may_have_changed: false,
          unemployment: { days_left: 0, days_used: 90, limit: 90 },
        }),
      ),
    );
    open();
    expect(
      await screen.findByText("OPT jobless days: limit reached — talk to your DSO today"),
    ).toBeTruthy();
  });

  it("never lets an unknown clock hide a contract that ends in 3 days", async () => {
    status([]);
    withWorkStatus("h1b");
    server.use(
      http.get("/api/v1/contracts", () =>
        HttpResponse.json({
          items: [
            { id: "c1", status: "active", client: "Acme", start_date: day(-50), end_date: day(3) },
          ],
          next_cursor: null,
        }),
      ),
    );
    const { container } = open();
    expect(await screen.findByText(/Contract with Acme: 3 of 53 days left/)).toBeTruthy();
    // The unknown clock is a second line (desktop) and a tappable "+1 more" (phone).
    expect(await screen.findByText("H-1B grace: unknown — add your last work day")).toBeTruthy();
    const more = screen.getByRole("link", { name: "+1 more" });
    expect(more.getAttribute("href")).toBe("/me/status");
    // The first line in the page is the known deadline.
    expect(container.querySelector("a")?.textContent).toMatch(/Contract with Acme/);
  });

  it("hides a calm clock on phone widths except on Today", async () => {
    status([]);
    server.use(
      http.get("/api/v1/contracts", () =>
        HttpResponse.json({
          items: [
            { id: "c1", status: "active", client: "Acme", start_date: day(-5), end_date: day(233) },
          ],
          next_cursor: null,
        }),
      ),
    );
    const { container, unmount } = open("/jobs");
    await screen.findByText(/Contract with Acme/);
    expect(container.firstElementChild?.className).toContain("max-md:hidden");
    unmount();
    const today = open("/");
    await screen.findByText(/Contract with Acme/);
    expect(today.container.firstElementChild?.className).not.toContain("max-md:hidden");
  });

  it("shows an urgent clock (under 30 days) on phone widths on every page", async () => {
    status([{ id: "b", kind: "ead_end", label: "EAD ends", days_left: 12, ends_on: day(12) }]);
    const { container } = open("/jobs");
    await screen.findByText(/EAD ends: 12 days left/);
    expect(container.firstElementChild?.className).not.toContain("max-md:hidden");
  });

  it("shows an unknown legal clock on phone widths on every page", async () => {
    status([]);
    withWorkStatus("opt");
    const { container } = open("/jobs");
    await screen.findByText("OPT clock: unknown — add your start date");
    expect(container.firstElementChild?.className).not.toContain("max-md:hidden");
  });

  it("shows the OPT limit-reached line before an older ended date", async () => {
    server.use(
      http.get("/api/v1/me/status", () =>
        HttpResponse.json({
          checked: day(-1),
          clocks: [
            { id: "a", kind: "ead_end", label: "EAD", days_left: -30, ends_on: "2026-11-01" },
          ],
          note: "",
          rules_may_have_changed: false,
          unemployment: { days_left: 0, days_used: 90, limit: 90 },
        }),
      ),
    );
    open();
    expect(
      await screen.findByText("OPT jobless days: limit reached — talk to your DSO today"),
    ).toBeTruthy();
    expect(screen.queryByText(/EAD ended/)).toBeNull();
  });
});
