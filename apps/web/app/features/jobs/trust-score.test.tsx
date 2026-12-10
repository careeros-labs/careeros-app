import type { TrustScoreOut } from "@careeros/api-client";
import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeJob } from "../../mocks/jobs";
import { openJobs, server } from "./test-setup";

const job = makeJob();
const trust: TrustScoreOut = {
  score: 42,
  note: "Starts at 50. A hint to check, never a verdict.",
  inputs: [
    {
      code: "sender_checks",
      label: "Checks on the sender's address",
      known: true,
      value: "1 weaker sign",
      source: "Our checks on your job mail of 3 Dec.",
      points: -8,
    },
    {
      code: "e_verify",
      label: "E-Verify listing",
      known: false,
      value: "not known",
      source: "No E-Verify list has been imported yet.",
      points: 0,
    },
  ],
};

function open(answer: TrustScoreOut) {
  server.use(
    http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)),
    http.get(`/api/v1/jobs/${job.id}/trust`, () => HttpResponse.json(answer)),
  );
  openJobs(`/jobs/${job.id}`);
}

describe("Trust on a job", () => {
  it("co_trust_01_shows_the_number_and_each_input_with_its_source", async () => {
    open(trust);
    const box = await screen.findByRole("region", { name: "Trust" });
    expect(box.textContent).toContain("42 of 100");
    expect(box.textContent).toContain("Checks on the sender's address: 1 weaker sign (−8)");
    expect(box.textContent).toContain("Our checks on your job mail of 3 Dec.");
    expect(box.textContent).toContain("E-Verify listing: not known");
    expect(box.textContent).toContain("No E-Verify list has been imported yet.");
    expect(box.textContent).not.toMatch(/scam|danger|fraud/i);
  });

  it("co_trust_01_says_so_when_nothing_is_known", async () => {
    open({ ...trust, score: null, inputs: trust.inputs.slice(1) });
    const box = await screen.findByRole("region", { name: "Trust" });
    expect(box.textContent).toContain("Not enough known");
    expect(box.textContent).not.toContain("of 100");
  });
});
