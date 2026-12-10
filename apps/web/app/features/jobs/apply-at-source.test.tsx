import type { JobDetail } from "@careeros/api-client";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOBS, makeJob } from "../../mocks/jobs";
import { openJobs, server } from "./test-setup";

const agencyJob = JOBS[1]!;

function open(job: JobDetail) {
  server.use(http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)));
  openJobs(`/jobs/${job.id}`);
}

describe("Apply at the source", () => {
  it("links to the same opening on the employer's site, with the proof", async () => {
    open(agencyJob);
    const section = await screen.findByRole("region", { name: "Apply at the source" });
    expect(within(section).getByRole("list", { name: "Why we think so" }).textContent).toBe(
      "Both postings give requisition ID EB-4521.",
    );
    // The company sits in its own <bdi>, so the name is matched loosely and the text exactly.
    const apply = within(section).getByRole("link", { name: /^Apply on/ });
    expect(apply.textContent).toBe("Apply on Example Bank's site");
    expect(apply.getAttribute("href")).toBe(
      "https://careers.example.com/example-bank/jobs/4521/apply",
    );
    expect(apply.getAttribute("rel")).toContain("noopener");
    expect(
      within(section).getByRole("link", { name: "See that posting" }).getAttribute("href"),
    ).toBe("/jobs/0193b0a0-0000-7000-8000-00000000a0b1");
    expect(section.textContent).toContain("do not apply again yourself");
  });

  it("says possibly the same job, with each piece of evidence, when there is no proof", async () => {
    open(
      makeJob({
        apply_at_source: {
          match: "possibly_same",
          job_id: "0193b0a0-0000-7000-8000-00000000a0b2",
          title: "QA Lead",
          company: "Example Bank",
          apply_url: "https://careers.example.com/example-bank/jobs/9",
          evidence: ["Same company: Example Bank", "Same title: QA Lead", "Both are remote"],
        },
      }),
    );
    const section = await screen.findByRole("region", { name: "Possibly the same job" });
    expect(section.textContent).toContain("Check it before you apply");
    const why = within(section).getByRole("list", { name: "Why we think so" });
    expect(
      within(why)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(["Same company: Example Bank", "Same title: QA Lead", "Both are remote"]);
  });

  it("shows nothing when no employer posting is found", async () => {
    const job = makeJob({ apply_at_source: null });
    open(job);
    await screen.findByRole("heading", { name: job.title });
    expect(
      screen.queryByRole("region", { name: /Apply at the source|Possibly the same job/ }),
    ).toBeNull();
  });

  it("never links an unsafe address", async () => {
    open(
      makeJob({
        apply_at_source: { ...agencyJob.apply_at_source!, apply_url: "javascript:alert(1)" },
      }),
    );
    const section = await screen.findByRole("region", { name: "Apply at the source" });
    expect(within(section).queryByRole("link", { name: /Apply on/ })).toBeNull();
    expect(section.textContent).toContain("Apply on Example Bank's site");
  });
});
