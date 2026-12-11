import type { JobQualityOut, RequisitionOut } from "@careeros/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { JOBS, OPEN_TO_YOU_RULE, makeJob, toCard } from "../../mocks/jobs";
import { earliestCopy, honestyLine } from "./format";
import { JobCard } from "./job-card";
import { JobRow } from "./job-row";
import { openJobs, server } from "./test-setup";

afterEach(cleanup);

const quality = (days: string, reposts: string): JobQualityOut => ({
  score: 70,
  parts: [
    { code: "days_open", points: -10, reason: days },
    { code: "reposts", points: -10, reason: reposts },
    { code: "pay", points: 0, reason: "Pay given" },
  ],
});
const requisition = (first_seen_at: string): RequisitionOut => ({
  id: "0193b0a0-0000-7000-8000-00000000b001",
  copies: 1,
  first_seen_at,
  repost_count: 3,
});
const reposted = makeJob({
  posted_at: "2026-12-03T09:00:00Z",
  first_seen_at: "2026-12-03T10:00:00Z",
  requisition: requisition("2026-11-12T08:00:00Z"),
  quality: quality("Open 41 days", "Reposted 3 times"),
});

describe("Job honesty facts", () => {
  it("co_ing_08_keeps_days_open_only_when_an_earlier_copy_makes_it_older_than_posted", () => {
    // Posted Dec 3, but the earliest copy was seen Nov 12: the row must not look new.
    expect(honestyLine(reposted)).toBe("Open 41 days · Reposted 3 times");
    const fresh = makeJob({ requisition: null, quality: quality("Open 3 days", "Not reposted") });
    expect(honestyLine(fresh)).toBe("Not reposted");
    expect(honestyLine(makeJob({ quality: null }))).toBe("");
    // A closed repost is not open at all.
    expect(honestyLine({ ...reposted, closed: true })).toBe("Reposted 3 times");
  });

  it("co_ing_02_names_the_earliest_copy_so_a_repost_never_looks_new", () => {
    expect(earliestCopy(reposted)).toBe("first seen Nov 12 (earliest copy)");
    const sameDay = makeJob({ requisition: requisition("2026-12-07T08:00:00Z") });
    expect(earliestCopy(sameDay)).toBeNull();
    expect(earliestCopy(makeJob({ requisition: null }))).toBeNull();
  });

  it("co_ing_08_card_and_row_carry_the_facts_and_no_sponsor_guess", () => {
    const card = toCard(reposted);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <JobCard job={card} detailsHref={`/jobs/${card.id}`} />
          <ul>
            <JobRow job={card} href={`/jobs/${card.id}`} selected={false} onPick={() => {}} />
          </ul>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    // The earliest copy is older than the posted date, so "Open 41 days" adds a fact here.
    expect(screen.getAllByText("Open 41 days · Reposted 3 times")).toHaveLength(2);
    expect(document.body.textContent).not.toMatch(/sponsor/i);
  });

  it("hides the score of a job that is not open to you in the list row", () => {
    const card = toCard(
      makeJob({
        fit: { score: 40, label: "low", reasons: [] },
        open_to_you: {
          ...OPEN_TO_YOU_RULE,
          state: "not_open",
          reason: "Limited.",
          quote: "US citizens only",
        },
      }),
    );
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <ul>
            <JobRow job={card} href={`/jobs/${card.id}`} selected={false} onPick={() => {}} />
          </ul>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(document.body.textContent).toContain("Not open to you");
    expect(document.body.textContent).not.toContain("40 · Low");
  });

  it("co_ing_02_job_detail_says_when_the_opening_was_first_seen", async () => {
    server.use(http.get(`/api/v1/jobs/${reposted.id}`, () => HttpResponse.json(reposted)));
    openJobs(`/jobs/${reposted.id}`);
    expect(await screen.findByText(/first seen Nov 12 \(earliest copy\)/)).toBeTruthy();
  });

  it("f3_mock_jobs_count_days_open_from_their_own_dates_like_the_api", () => {
    // One freshness truth: the fake data counts from posted_at, else first_seen_at.
    const daysPart = (j: (typeof JOBS)[number]) =>
      j.quality?.parts.find((p) => p.code === "days_open")?.reason;
    expect(JOBS.map((j) => [j.activity.days_open, daysPart(j)])).toEqual([
      [3, "Open 3 days"],
      [1, "Open 1 day"],
      [20, "Open 20 days"],
    ]);
  });

  it("f3_a_closed_job_row_does_not_say_open", () => {
    const closed = makeJob({ closed: true, quality: quality("Open 41 days", "Reposted 3 times") });
    expect(honestyLine(closed)).toBe("Reposted 3 times");
  });
});
