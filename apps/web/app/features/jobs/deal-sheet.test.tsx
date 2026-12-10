import type { JobCard } from "@careeros/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { JOBS, JOB_RUBRIC, makeJob, toCard } from "../../mocks/jobs";
import { makeVendor } from "../../mocks/network";
import { server } from "../../mocks/test-server";
import { DealSheet } from "./deal-sheet";

afterEach(cleanup);

const NOW = new Date("2026-12-10T12:00:00Z");
const [acme, lakeside] = JOBS.map(toCard) as [JobCard, JobCard];
const FLOOR = { amount: "65", period: "hour" as const };

function sheet(job: JobCard, floor: typeof FLOOR | undefined = FLOOR) {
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
        <DealSheet job={job} floor={floor} now={NOW} onClose={() => {}} />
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
          open_to_you: { state: "not_open", reason: "US citizens only", quote: "US citizens only" },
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
    expect(rate.textContent).toContain("$5–$10 over your $65/hr floor");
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
});
