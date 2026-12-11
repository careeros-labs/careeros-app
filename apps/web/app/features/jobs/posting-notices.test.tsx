import type { JobDetail } from "@careeros/api-client";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeJob } from "../../mocks/jobs";
import { openJobs, server } from "./test-setup";

function open(job: JobDetail) {
  server.use(http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)));
  openJobs(`/jobs/${job.id}`);
}

const NONE = { value: null, quote: null, source: null, confidence: null };

describe("What the posting says (CO-FND-10)", () => {
  it("lists only the facts the posting states, each with its quote", async () => {
    open(
      makeJob({
        posting_notices: {
          vacancy_status: NONE,
          expected_hire_by: { ...NONE, value: "2027-01-15", quote: "Applications close Jan 15." },
          ai_used_disclosed: {
            ...NONE,
            value: "disclosed",
            quote: "We use AI to screen applications.",
          },
          jurisdiction: NONE,
        },
      }),
    );
    const section = await screen.findByRole("region", { name: "What the posting says" });
    const terms = within(section)
      .getAllByRole("term")
      .map((t) => t.textContent);
    expect(terms).toEqual(["Hire by", "AI screening"]);
    expect(section.textContent).toContain("We use AI to screen applications.");
    expect(section.textContent).toContain("2027-01-15");
  });

  it("shows nothing when the posting says none of them", async () => {
    open(
      makeJob({
        posting_notices: {
          vacancy_status: { ...NONE, value: "pipeline_only", quote: "Join our talent pool." },
          expected_hire_by: NONE,
          ai_used_disclosed: NONE,
          jurisdiction: NONE,
        },
      }),
    );
    await screen.findByRole("heading", { name: "Senior Data Engineer" });
    expect(screen.queryByRole("region", { name: "What the posting says" })).toBeNull();
  });
});
