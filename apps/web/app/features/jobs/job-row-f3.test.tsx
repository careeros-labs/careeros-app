import type { JobCard, MyApplication } from "@careeros/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { OPEN_TO_YOU_RULE, makeJob, toCard } from "../../mocks/jobs";
import { server } from "../../mocks/test-server";
import { JobRow } from "./job-row";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function row(job: JobCard, actions?: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <JobRow
          job={job}
          href={`/jobs/${job.id}`}
          selected={false}
          onPick={() => {}}
          actions={actions}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return screen.getByRole("link");
}

const mine = (stage: MyApplication["stage"]): MyApplication => ({
  id: "0193b0a0-0000-7000-8000-0000000000f1",
  stage,
});

describe("Job row, F3.1", () => {
  it("f3_score_column_says_match_estimate_and_leaves_the_preferences_hint_to_the_page", () => {
    const scored = row(toCard(makeJob({ fit: { score: 82, label: "good", reasons: [] } })));
    expect(scored.textContent).toContain("82 · Good");
    expect(scored.textContent).toContain("match, estimate");
    cleanup();
    // Said once above the list (owner's screenshot: it repeated on every row and card).
    expect(row(toCard(makeJob({ fit: null }))).textContent).not.toContain("Set preferences");
  });

  it("f3_an_application_replaces_the_score", () => {
    const applied = row(
      toCard(
        makeJob({
          fit: { score: 82, label: "good", reasons: [] },
          my_application: mine("applied"),
        }),
      ),
    );
    expect(applied.textContent).toContain("— Applied");
    expect(applied.textContent).not.toContain("82");
    cleanup();
    expect(row(toCard(makeJob({ my_application: mine("rejected") }))).textContent).toContain(
      "— Not selected",
    );
    cleanup();
    // The real stage, not just "Applied".
    expect(row(toCard(makeJob({ my_application: mine("interview") }))).textContent).toContain(
      "— Interview",
    );
  });

  it("says why the job fits in one line, the bad news first", () => {
    const job = toCard(makeJob());
    const fit = {
      score: 70,
      label: "good" as const,
      reasons: [
        { fact: "title" as const, status: "match" as const, text: "The title matches." },
        {
          fact: "workplace" as const,
          status: "miss" as const,
          text: "On-site; you asked for remote.",
        },
      ],
    };
    expect(row({ ...job, fit }).textContent).toContain(
      "On-site; you asked for remote. · The title matches.",
    );
    cleanup();
    expect(row({ ...job, fit: null }).textContent).not.toContain("The title matches.");
  });

  it("f3_resting_on_a_row_loads_the_job_ahead_after_80_ms", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const asked: string[] = [];
    const job = toCard(makeJob());
    server.use(
      http.get(`/api/v1/jobs/${job.id}`, () => {
        asked.push(job.id);
        return HttpResponse.json(makeJob());
      }),
    );
    const link = row(job);
    fireEvent.pointerEnter(link);
    fireEvent.pointerLeave(link); // a pass over the row is not a rest on it
    await act(() => vi.advanceTimersByTimeAsync(200));
    expect(asked).toEqual([]);
    fireEvent.pointerEnter(link);
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(asked).toEqual([job.id]);
  });

  it("f3_keyboard_focus_loads_the_job_ahead_after_the_same_wait", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const asked: string[] = [];
    const job = toCard(makeJob());
    server.use(
      http.get(`/api/v1/jobs/${job.id}`, () => {
        asked.push(job.id);
        return HttpResponse.json(makeJob());
      }),
    );
    const link = row(job);
    fireEvent.focus(link);
    fireEvent.blur(link); // holding J or K passes over rows: no load for each one
    await act(() => vi.advanceTimersByTimeAsync(200));
    expect(asked).toEqual([]);
    fireEvent.focus(link);
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(asked).toEqual([job.id]);
  });

  it("f3_the_score_has_its_own_column_and_the_actions_sit_inside_the_card", () => {
    const link = row(
      toCard(makeJob({ fit: { score: 82, label: "good", reasons: [] } })),
      <button type="button">Pass</button>,
    );
    const card = screen.getByRole("button", { name: "Pass" }).closest("[data-job-card]");
    expect(card?.contains(link)).toBe(true);
    // The title has its line to itself, so a long title never wraps around the score.
    const title = screen.getByText("Senior Data Engineer");
    expect(title.parentElement?.textContent).not.toContain("match, estimate");
  });

  it("f3_a_job_not_open_to_you_shows_no_score", () => {
    const link = row(
      toCard(
        makeJob({
          fit: { score: 82, label: "good", reasons: [] },
          open_to_you: {
            ...OPEN_TO_YOU_RULE,
            state: "not_open",
            reason: "US citizens only",
            quote: "Must be a US citizen.",
          },
        }),
      ),
    );
    expect(link.textContent).not.toContain("82");
    expect(link.textContent).not.toContain("match, estimate");
    expect(link.textContent).toContain("Not open to you");
  });
});
