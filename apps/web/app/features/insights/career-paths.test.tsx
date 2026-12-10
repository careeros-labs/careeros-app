import type { CareerPathsOut } from "@careeros/api-client";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { CareerPaths } from "./career-paths";

// Fictional counts for the tests only.
const SOURCES = [
  { name: "O*NET OnLine: occupation details", url: "https://www.onetonline.org/" },
  { name: "BLS Occupational Outlook Handbook", url: "https://www.bls.gov/ooh/" },
];

function fake(answer: CareerPathsOut) {
  server.use(http.get("/api/v1/career-paths", () => HttpResponse.json(answer)));
}

function open() {
  return renderScreens({ "/": CareerPaths }, "/");
}

describe("Career paths", () => {
  it("suggests the path both stories and jobs point to, with counts and links", async () => {
    fake({
      paths: [
        { path: "Data", stories: 3, jobs: 7 },
        { path: "Backend", stories: 0, jobs: 2 },
        { path: "Applied AI", stories: 0, jobs: 0 },
      ],
      best: "Data",
      sources: SOURCES,
    });
    open();
    expect((await screen.findByText(/Suggestion: look at/)).textContent).toBe(
      "Suggestion: look at Data roles first. 3 of your confirmed stories and 7 of your open tracked jobs point there.",
    );
    const row = screen.getByRole("row", { name: /Backend/ });
    expect(
      within(row)
        .getAllByRole("cell")
        .map((c) => c.textContent),
    ).toEqual(["0", "2"]);
    expect(
      screen.getByRole("link", { name: /BLS Occupational Outlook Handbook/ }).getAttribute("href"),
    ).toBe("https://www.bls.gov/ooh/");
  });

  it("says why there is no suggestion yet", async () => {
    fake({
      paths: [{ path: "Backend", stories: 0, jobs: 4 }],
      best: null,
      sources: SOURCES,
    });
    open();
    expect(
      await screen.findByText("No suggestion yet: confirm some stories and track some jobs first."),
    ).toBeTruthy();
  });
});
