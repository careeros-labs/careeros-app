import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeJob } from "../../mocks/jobs";
import { openJobs, server } from "./test-setup";

function showJob(job: ReturnType<typeof makeJob>) {
  server.use(http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)));
  openJobs(`/jobs/${job.id}`);
}

describe("Know your rights", () => {
  it("reminds that you can ask for the pay range when the job shows no pay", async () => {
    showJob(makeJob({ pay: null }));
    const facts = await screen.findByRole("region", { name: "Contract facts" });

    expect(
      within(facts).getByText(
        "Some US states and cities require a pay range in job posts; you can ask for it.",
      ),
    ).toBeTruthy();
    const box = within(facts).getByText("Know your rights").closest("details");
    expect(box?.open).toBe(false);
    const text = box?.textContent ?? "";
    expect(text).toContain("never asks you to pay");
    expect(text).toContain("consent form");
    expect(text).toContain("only after you accept a job offer");
    expect(text).toContain("General information, not legal advice.");
    const sources = within(box as HTMLElement).getAllByRole("link");
    expect(sources.map((a) => new URL(a.getAttribute("href") ?? "").hostname)).toEqual([
      "www.consumer.ftc.gov",
      "www.consumerfinance.gov",
      "www.e-verify.gov",
    ]);
    expect(sources.every((a) => a.getAttribute("rel")?.includes("noopener"))).toBe(true);
  });

  it("says nothing when the job shows its pay", async () => {
    showJob(makeJob());
    await screen.findByRole("region", { name: "Contract facts" });
    expect(screen.queryByText("Know your rights")).toBeNull();
  });
});
