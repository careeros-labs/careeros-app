import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../mocks/test-server";
import { ShellClock } from "./shell-clock";

const day = (offset: number) =>
  new Date(Date.now() + offset * 86_400_000).toISOString().slice(0, 10);

function status(clocks: object[]) {
  server.use(
    http.get("/api/v1/me/status", () =>
      HttpResponse.json({ checked: day(-1), clocks, note: "", rules_may_have_changed: false }),
    ),
  );
}

const open = () => renderScreens({ "/": ShellClock }, "/");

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
});
