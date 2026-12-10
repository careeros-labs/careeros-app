import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { PREFERENCES, PROFILE } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import { KnownSummary } from "./known-summary";

function open(evidence: unknown[]) {
  server.use(
    http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
    http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(PREFERENCES)),
    http.get("/api/v1/resumes", () => HttpResponse.json([])),
    http.get("/api/v1/evidence", () => HttpResponse.json({ items: evidence })),
  );
  return renderScreens({ "/me": KnownSummary }, "/me");
}

describe("KnownSummary", () => {
  it("says how much is known, and names the one step for what is missing", async () => {
    open([]);
    // titles, places, pay floor known; work status and resume not.
    expect(await screen.findByRole("heading", { name: "Profile 3 of 5 known" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Upload your resume" })).toBeTruthy();
    expect(screen.getByText(/you confirm each one/i)).toBeTruthy();
  });

  it("marks what was read from a resume as Fairly sure with its line until confirmed", async () => {
    open([
      { id: "e1", origin: "resume", verified: false, source_line: 12, where: "Example Bank" },
      { id: "e2", origin: "typed", verified: true, source_line: null, where: "Example Health" },
    ]);
    expect(await screen.findByText("Fairly sure · from your resume line 12")).toBeTruthy();
    expect(screen.getByText("Example Bank")).toBeTruthy();
    expect(screen.queryByText("Example Health")).toBeNull();
  });
});
