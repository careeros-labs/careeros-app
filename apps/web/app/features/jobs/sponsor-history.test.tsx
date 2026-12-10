import type { JobDetail, PreferencesOutput } from "@careeros/api-client";
import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeJob } from "../../mocks/jobs";
import { PREFERENCES, PROFILE } from "../../mocks/profile";
import { openJobs, server } from "./test-setup";

const job: JobDetail = makeJob({
  sponsor_history: {
    legal_name: "EXAMPLE HEALTH LLC",
    years: [
      { fiscal_year: 2025, filings: 42, certified: 40, new_positions: 21 },
      { fiscal_year: 2024, filings: 1, certified: 1, new_positions: 1 },
    ],
    source: "US Department of Labor, LCA disclosure data",
    files: "LCA_Disclosure_Data_FY2025_Q1.xlsx, LCA_Disclosure_Data_FY2025_Q4.xlsx",
    as_of: "2025-09-30",
    note: "An LCA is a wage filing, not a promise to sponsor you. We matched the employer by name, and that match can be wrong.",
  },
});

function openAs(workStatus: PreferencesOutput["work_status"] | "no profile") {
  server.use(
    http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)),
    http.get("/api/v1/profiles", () =>
      HttpResponse.json(workStatus === "no profile" ? [] : [PROFILE]),
    ),
    http.get("/api/v1/profiles/:id/preferences", () =>
      HttpResponse.json({
        ...PREFERENCES,
        work_status: workStatus === "no profile" ? null : workStatus,
        work_status_consent: true,
      }),
    ),
  );
  openJobs(`/jobs/${job.id}`);
}

describe("H-1B filing history on a job", () => {
  it("co_fnd_11_shows_the_years_the_filed_name_and_the_source_to_someone_who_needs_sponsorship", async () => {
    openAs("opt");
    const box = await screen.findByRole("region", { name: "H-1B filing history" });
    expect(box.textContent).toContain(
      "FY2025: 42 LCAs filed, 40 certified, 21 new positions requested",
    );
    expect(box.textContent).toContain("FY2024: 1 LCA filed, 1 certified, 1 new position requested");
    expect(box.textContent).not.toMatch(/likely|hires/i);
    expect(box.textContent).toContain("Filed as EXAMPLE HEALTH LLC");
    expect(box.textContent).toContain(
      "Source: US Department of Labor, LCA disclosure data, as of Sep 30, 2025.",
    );
    expect(box.textContent).toContain("not a promise to sponsor you");
  });

  it("greencard_hides_it_for_a_green_card_holder", async () => {
    openAs("green_card");
    expect(await screen.findByRole("heading", { name: job.title })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "H-1B filing history" })).toBeNull();
  });

  it("co_fnd_11_hides_it_when_no_work_status_is_saved", async () => {
    openAs("no profile");
    expect(await screen.findByRole("heading", { name: job.title })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "H-1B filing history" })).toBeNull();
  });
});
