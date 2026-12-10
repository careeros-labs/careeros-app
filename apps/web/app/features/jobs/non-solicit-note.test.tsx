import type { JobDetail } from "@careeros/api-client";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeJob } from "../../mocks/jobs";
import { openJobs, server } from "./test-setup";

const CONTRACT = "0193b0a0-0000-7000-8000-0000000c0a01";

function open(job: JobDetail) {
  server.use(http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)));
  openJobs(`/jobs/${job.id}`);
}

describe("Non-solicit note", () => {
  it("names both clients as written, the vendor to ask, and links to the checklist", async () => {
    open(
      makeJob({
        non_solicit: [
          {
            contract_id: CONTRACT,
            contract_client: "Example Bank",
            job_client: "Example Bank, N.A.",
            vendor: "Apex Staffing",
          },
        ],
      }),
    );
    const note = await screen.findByRole("note", { name: "Non-solicit" });
    expect(note.textContent).toBe(
      "This job names Example Bank, N.A.; your Apex Staffing contract's client is Example Bank." +
        " Its checklist marks Non-solicit as in the contract." +
        " The term length isn't recorded: check your contract." +
        " Ask Apex Staffing first, or wait. Open the contract checklist." +
        " Information, not legal advice.",
    );
    expect(note.querySelectorAll("bdi")).toHaveLength(4);
    expect(
      within(note).getByRole("link", { name: "Open the contract checklist" }).getAttribute("href"),
    ).toBe(`/money/contracts/${CONTRACT}#terms-heading`);
  });

  it("asks the other side of the contract when no vendor was saved", async () => {
    open(
      makeJob({
        non_solicit: [
          {
            contract_id: CONTRACT,
            contract_client: "Example Bank",
            job_client: "Example Bank",
            vendor: null,
          },
        ],
      }),
    );
    const note = await screen.findByRole("note", { name: "Non-solicit" });
    expect(note.textContent).toContain("your contract's client is Example Bank.");
    expect(note.textContent).toContain("Ask the other side of that contract first, or wait.");
  });

  it("shows nothing when no contract of yours names this client", async () => {
    open(makeJob({ non_solicit: [] }));
    await screen.findByRole("heading", { level: 2 });
    expect(screen.queryByRole("note", { name: "Non-solicit" })).toBeNull();
  });
});
