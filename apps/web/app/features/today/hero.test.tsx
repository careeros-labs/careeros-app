import type { MeOut } from "@careeros/api-client";
import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { PREFERENCES, PROFILE } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import Today from "../../routes/today";
import { wantsOf } from "./hero";

const ME: MeOut = {
  id: "0193b0a0-0000-7000-8000-000000000001",
  email: "ravi@example.com",
  name: "Ravi Kumar",
  role: "member",
  workspace_id: "0193b0a0-0000-7000-8000-000000000002",
  flags: {},
  timezone: null,
  needs_acceptance: false,
  locale: "en-US",
  currency: "USD",
};

describe("Today hero", () => {
  it("turns the saved preferences into short words", () => {
    expect(wantsOf(PREFERENCES)).toEqual([
      "Wants Data Engineer",
      "C2C",
      "$65/hr or more",
      "Austin, TX",
      "Remote preferred",
    ]);
    expect(wantsOf({})).toEqual([]);
  });

  it("shows who is searching and what they want, with one Edit link to Me", async () => {
    server.use(
      http.get("/api/v1/me", () => HttpResponse.json(ME)),
      http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
      http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(PREFERENCES)),
    );
    renderScreens({ "/": Today }, "/");
    await screen.findByText("Ravi Kumar");
    const hero = screen.getByRole("region", { name: "Your search" });
    await screen.findByText(/Wants Data Engineer · C2C · \$65\/hr or more/);
    expect(hero.textContent).toContain("Austin, TX · Remote preferred");
    expect(screen.getByRole("link", { name: "Edit" }).getAttribute("href")).toBe("/me");
  });
});
