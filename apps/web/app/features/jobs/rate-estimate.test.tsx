import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it } from "vitest";

import { resetGap, saveGap } from "../../lib/rate-gap";
import { makeJob, searchPage } from "../../mocks/jobs";
import { PREFERENCES, PROFILE } from "../../mocks/profile";
import { openJobs, searchReturns, server } from "./test-setup";

// A C2C-only job paying $70/hr; Ravi's C2C floor is $65/hr (PREFERENCES).
const job = makeJob({
  tax_terms: { value: ["c2c"], quote: "C2C only", source: "rules", confidence: 0.9 },
  pay: {
    min: { amount: "70", currency: "USD", period: "hour" },
    max: { amount: "70", currency: "USD", period: "hour" },
    quote: "$70/hr C2C",
  },
});

function withFloor() {
  server.use(
    http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
    http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(PREFERENCES)),
    http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)),
  );
}

beforeEach(() => resetGap());

describe("rate estimate on jobs", () => {
  it("shows the W2 estimate and the floor check on the row", async () => {
    withFloor();
    searchReturns(searchPage([job]));
    openJobs("/jobs");

    const row = within(await screen.findByRole("list", { name: "Jobs" })).getByRole("link");
    expect(await within(row).findByText(/Meets your \$65 C2C floor/)).toBeTruthy();
    expect(row.textContent).toContain("≈ $56–61/hr W2 (rule of thumb)");
  });

  it("uses the range saved in Settings", async () => {
    saveGap({ min: 15, max: 20 });
    searchReturns(searchPage([job]));
    openJobs("/jobs");

    expect(await screen.findByText(/≈ \$58–61\/hr W2 \(rule of thumb\)/)).toBeTruthy();
  });

  it("shows no estimate when the tax term is unknown", async () => {
    searchReturns(searchPage([{ ...job, tax_terms: { value: null } }]));
    openJobs("/jobs");

    await screen.findByText("About 1 job");
    expect(screen.queryByText(/rule of thumb/)).toBeNull();
  });

  it("explains how the estimate works in the job detail, and says it is not tax advice", async () => {
    withFloor();
    openJobs(`/jobs/${job.id}`);

    const facts = await screen.findByRole("region", { name: "Contract facts" });
    expect(await within(facts).findByText(/Meets your \$65 C2C floor/)).toBeTruthy();
    const how = within(facts).getByText("How we estimate").closest("details");
    expect(how?.textContent).toContain("15% to 25%");
    expect(how?.textContent).toContain(
      "$70 ÷ 1.25 = $56.00 and $70 ÷ 1.15 = $60.87, so $70/hr C2C ≈ $56–61/hr W2",
    );
    expect(how?.textContent).toContain("2,080");
    expect(how?.textContent).toContain("not tax advice");
  });
});
