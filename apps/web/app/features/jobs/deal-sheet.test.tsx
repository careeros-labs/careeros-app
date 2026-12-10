import type { JobCard } from "@careeros/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { JOBS, JOB_RUBRIC, OPEN_TO_YOU_RULE, makeJob, toCard } from "../../mocks/jobs";
import { makeVendor } from "../../mocks/network";
import { server } from "../../mocks/test-server";
import { DealSheet } from "./deal-sheet";

afterEach(cleanup);

const NOW = new Date("2026-12-10T12:00:00Z");
const [acme, lakeside] = JOBS.map(toCard) as [JobCard, JobCard];
type Floors = { amount: string; currency: string; period: string; tax_term: string }[];
const FLOORS: Floors = [{ amount: "65", currency: "USD", period: "hour", tax_term: "c2c" }];

function sheet(job: JobCard, floors: Floors = FLOORS) {
  server.use(
    http.get(`/api/v1/jobs/${job.id}/rubric`, () => HttpResponse.json(JOB_RUBRIC)),
    http.get("/api/v1/network/vendors", () =>
      HttpResponse.json({
        items: [
          makeVendor({
            name: "Lakeside Talent Partners",
            scorecard: {
              ...makeVendor().scorecard,
              rtrs: 2,
              active_rtrs: 1,
              submissions: 2,
              replies: 1,
            },
          }),
        ],
      }),
    ),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <DealSheet job={job} floors={floors} now={NOW} onClose={() => {}} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return screen.getByRole("complementary", { name: "Deal sheet" });
}

describe("Deal sheet, v3", () => {
  it("v3_header_has_the_match_only_when_the_job_is_open_to_you", () => {
    const fit = { score: 82, label: "good" as const, reasons: [] };
    const box = sheet(toCard(makeJob({ fit })));
    expect(within(box).getByRole("heading", { name: "Senior Data Engineer" })).toBeTruthy();
    expect(box.textContent).toContain("82 · Good");
    cleanup();
    const closed = sheet(
      toCard(
        makeJob({
          fit,
          open_to_you: {
            ...OPEN_TO_YOU_RULE,
            state: "not_open",
            reason: "US citizens only",
            quote: "US citizens only",
          },
        }),
      ),
    );
    expect(closed.textContent).not.toContain("82");
    expect(closed.textContent).toContain("Not open to you");
  });

  it("v3_who_pays_whom_comes_from_the_posting_and_never_shows_a_cut", () => {
    const box = sheet(lakeside);
    const pays = within(box).getByRole("region", { name: "Who pays whom" });
    expect(pays.textContent).toContain("Example Bank");
    expect(pays.textContent).toContain("Lakeside Talent Partners");
    expect(pays.textContent).toContain("You (W2)");
    expect(pays.textContent).toContain("From the posting");
    expect(pays.textContent?.toLowerCase()).not.toContain("cut");
  });

  it("v3_rate_against_your_floor_with_its_source_and_no_market_band", () => {
    const box = sheet(acme);
    const rate = within(box).getByRole("region", { name: "Rate vs your floor" });
    expect(rate.textContent).toContain("$70–$75/hr");
    // acme says "C2C or W2"; only a C2C floor is saved, so only that line.
    expect(rate.textContent).toContain("$5–$10 above your C2C floor of $65/hr");
    expect(rate.textContent).not.toContain("W2 floor");
    expect(rate.textContent).toContain("from the posting");
    expect(rate.textContent?.toLowerCase()).not.toContain("market");
    cleanup();
    const none = within(sheet(lakeside)).getByRole("region", { name: "Rate vs your floor" });
    expect(none.textContent).toContain("Pay not stated");
  });

  it("v3_requirements_count_proven_missing_and_mentioned", async () => {
    const box = sheet(acme);
    const req = within(box).getByRole("region", { name: /Requirements/ });
    expect(await within(req).findByText("1 proven · 1 missing · 1 mentioned only")).toBeTruthy();
  });

  it("v3_vendor_record_is_your_own_history", async () => {
    const box = sheet(lakeside);
    const rec = within(box).getByRole("region", { name: /Your history/ });
    expect(await within(rec).findByText(/2 RTRs · 1 of 2 submissions answered/)).toBeTruthy();
  });

  it("v3_actions_apply_tailor_and_save", () => {
    const box = sheet(acme);
    expect(within(box).getByRole("link", { name: /Apply/ }).getAttribute("href")).toBe(
      acme.apply_url,
    );
    expect(within(box).getByRole("link", { name: "Tailor resume" }).getAttribute("href")).toBe(
      `/jobs/${acme.id}#tailor-heading`,
    );
    expect(within(box).getByRole("button", { name: /^Save / })).toBeTruthy();
  });

  it("v3_a_w2_job_is_compared_with_the_w2_floor_never_the_first_one", () => {
    const w2 = toCard(
      makeJob({
        tax_terms: { value: ["w2"], quote: "W2 only", source: "rules", confidence: 0.9 },
        pay: {
          min: { amount: "55", currency: "USD", period: "hour" },
          max: { amount: "55", currency: "USD", period: "hour" },
          quote: "$55/hr W2",
        },
      }),
    );
    const rate = within(
      sheet(w2, [
        { amount: "65", currency: "USD", period: "hour", tax_term: "c2c" },
        { amount: "50", currency: "USD", period: "hour", tax_term: "w2" },
      ]),
    ).getByRole("region", { name: "Rate vs your floor" });
    // One number when low and high are the same; named by the tax term it is compared with.
    expect(rate.textContent).toContain("$5 above your W2 floor of $50/hr");
    expect(rate.textContent).not.toContain("C2C");
  });

  it("v3_no_floor_for_the_job_s_tax_term_means_no_verdict", () => {
    const w2 = toCard(
      makeJob({ tax_terms: { value: ["w2"], quote: "W2", source: "rules", confidence: 0.9 } }),
    );
    const rate = within(sheet(w2)).getByRole("region", { name: "Rate vs your floor" });
    expect(rate.textContent).not.toMatch(/above|below/);
  });

  it("v3_year_amounts_are_written_with_commas", () => {
    const yearly = toCard(
      makeJob({
        tax_terms: { value: ["w2"], quote: "W2", source: "rules", confidence: 0.9 },
        pay: {
          min: { amount: "150000", currency: "USD", period: "year" },
          max: { amount: "160000", currency: "USD", period: "year" },
          quote: null,
        },
      }),
    );
    const rate = within(
      sheet(yearly, [{ amount: "130000", currency: "USD", period: "year", tax_term: "w2" }]),
    ).getByRole("region", { name: "Rate vs your floor" });
    expect(rate.textContent).toContain("$20,000–$30,000 above your W2 floor of $130,000/yr");
  });

  it("v3_a_full_time_job_is_compared_with_the_full_time_floor", () => {
    const salaried = toCard(
      makeJob({
        tax_terms: { value: null, quote: null, source: null, confidence: null },
        employment_type: {
          value: ["full_time"],
          quote: "Full-time",
          source: "rules",
          confidence: 0.9,
        },
        pay: {
          min: { amount: "140000", currency: "USD", period: "year" },
          max: { amount: "150000", currency: "USD", period: "year" },
          quote: null,
        },
      }),
    );
    const rate = within(
      sheet(salaried, [
        { amount: "130000", currency: "USD", period: "year", tax_term: "full_time" },
      ]),
    ).getByRole("region", { name: "Rate vs your floor" });
    expect(rate.textContent).toContain("$10,000–$20,000 above your full-time floor of $130,000/yr");
  });

  it("v3_one_range_for_two_tax_terms_says_so", () => {
    const both = within(
      sheet(acme, [
        { amount: "65", currency: "USD", period: "hour", tax_term: "c2c" },
        { amount: "60", currency: "USD", period: "hour", tax_term: "w2" },
      ]),
    ).getByRole("region", { name: "Rate vs your floor" });
    expect(both.textContent).toContain("above your C2C floor");
    expect(both.textContent).toContain("above your W2 floor");
    expect(both.textContent).toContain("(the posting gives one range for C2C and W2)");
  });

  it("v3_the_one_range_note_names_the_same_terms_as_the_lines", () => {
    const both = toCard(
      makeJob({
        tax_terms: { value: ["w2"], quote: "W2", source: "rules", confidence: 0.9 },
        employment_type: {
          value: ["full_time"],
          quote: "Full-time",
          source: "rules",
          confidence: 0.9,
        },
        pay: {
          min: { amount: "140000", currency: "USD", period: "year" },
          max: { amount: "150000", currency: "USD", period: "year" },
          quote: null,
        },
      }),
    );
    const rate = within(
      sheet(both, [
        { amount: "130000", currency: "USD", period: "year", tax_term: "full_time" },
        { amount: "120000", currency: "USD", period: "year", tax_term: "w2" },
      ]),
    ).getByRole("region", { name: "Rate vs your floor" });
    expect(rate.textContent).toContain("(the posting gives one range for full-time and W2)");
  });
});
