import type { JobDetail } from "@careeros/api-client";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { OPEN_TO_YOU_RULE, makeJob } from "../../mocks/jobs";
import { openJobs, server } from "./test-setup";

const hoursAgo = (n: number) => new Date(Date.now() - n * 3_600_000).toISOString();

async function open(job: JobDetail) {
  server.use(http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)));
  openJobs(`/jobs/${job.id}`);
  await screen.findByRole("heading", { name: job.title });
}

const glance = () => screen.getByRole("region", { name: "At a glance" });

describe("Job page, F3.1", () => {
  it("f3_glance_shows_tax_terms_rate_with_its_source_and_match_as_an_estimate", async () => {
    await open(makeJob({ fit: { score: 82, label: "good", reasons: [] } }));
    expect(within(glance()).getByText("C2C, W2")).toBeTruthy();
    expect(glance().textContent).toContain("$70–$75/hr");
    expect(glance().textContent).toContain("from the posting");
    expect(glance().textContent).toContain("82 · Good");
    expect(glance().textContent).toContain("estimate");
    expect(within(glance()).getByRole("button", { name: "how it is worked out" })).toBeTruthy();
  });

  it("f3_without_preferences_there_is_no_match_number", async () => {
    // A match needs saved job preferences; skills alone never produce one.
    await open(makeJob({ fit: null }));
    expect(glance().textContent).toContain("Set your preferences to see how well jobs fit");
    expect(glance().textContent).not.toMatch(/\d+ · /);
  });

  it("f3_honesty_says_how_long_it_is_open_and_when_it_was_last_checked", async () => {
    await open(makeJob({ last_checked_at: hoursAgo(3) }));
    const honesty = screen.getByRole("region", { name: "Job honesty" });
    // "Open 3 days" is the posted line's fact ("Posted 3 days ago"), so it is said once, there.
    expect(honesty.textContent).not.toContain("Open 3 days");
    expect(honesty.textContent).toContain("open, checked 3h ago");
  });

  it("f3_the_header_holds_the_dated_facts_once_earliest_copy_copies_and_reposts", async () => {
    const requisition = {
      id: "x",
      copies: 2,
      first_seen_at: "2026-11-12T08:00:00Z",
      repost_count: 1,
    };
    const quality = {
      score: 70,
      parts: [
        { code: "days_open", points: -5, reason: "Open 29 days" },
        { code: "reposts", points: -10, reason: "Reposted once" },
        { code: "pay", points: 0, reason: "Pay given" },
      ],
    } satisfies JobDetail["quality"];
    await open(makeJob({ requisition, quality }));
    const honesty = screen.getByRole("region", { name: "Job honesty" });
    expect(honesty.textContent).not.toMatch(/Open \d+ days|eposted/);
    const header = screen.getByText(/earliest copy/).closest("p")!;
    expect(header.textContent).toContain("first seen Nov 12 (earliest copy)");
    expect(header.textContent).toContain("2 copies open");
    expect(screen.getAllByText(/Reposted once|Reposted \d+ times|Not reposted/)).toHaveLength(1);
  });

  it("f3_still_unknown_lists_what_the_posting_does_not_say", async () => {
    await open(makeJob({ pay: null }));
    const unknown = screen.getByRole("list", { name: "Still unknown" });
    expect(
      within(unknown)
        .getAllByRole("listitem")
        .map((i) => i.textContent),
    ).toEqual(["Pay", "Level", "End client"]);
  });

  it("f3_an_applied_job_has_no_save_or_pass", async () => {
    await open(
      makeJob({ my_application: { id: "0193b0a0-0000-7000-8000-0000000000f1", stage: "applied" } }),
    );
    expect(screen.getByText("You already have an application for this job.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Save / })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Pass/ })).toBeNull();
  });

  it("f3_a_closed_job_says_so_and_offers_no_apply_or_tailor", async () => {
    await open(makeJob({ closed: true, last_checked_at: null }));
    expect(screen.getByText("This job is closed.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Apply on the employer/ })).toBeNull();
    expect(screen.queryByRole("region", { name: "Tailored resume" })).toBeNull();
    expect(screen.getByRole("button", { name: /^Save / })).toBeTruthy(); // keeping a record is fine
    const honesty = screen.getByRole("region", { name: "Job honesty" });
    expect(honesty.textContent).toContain("Closed");
    expect(honesty.textContent).not.toMatch(/Open \d+ days/);
  });

  it("f3_a_job_not_open_to_you_has_no_match_in_the_glance", async () => {
    await open(
      makeJob({
        fit: { score: 82, label: "good", reasons: [] },
        open_to_you: {
          ...OPEN_TO_YOU_RULE,
          state: "not_open",
          reason: "US citizens only",
          quote: "Must be a US citizen.",
        },
      }),
    );
    expect(glance().textContent).not.toMatch(/\d+ · /);
    expect(glance().textContent).toContain("Not open to you");
  });
});
