import { cleanup, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it } from "vitest";

import { makeJob, toCard } from "../../mocks/jobs";
import { JobCard } from "./job-card";

afterEach(cleanup);

function renderCard(job = toCard(makeJob())) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <JobCard job={job} detailsHref={`/jobs/${job.id}`} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return screen.getByRole("article", { name: job.title });
}

it("shows the job facts, the contract type and the rate with its source", () => {
  const card = renderCard();
  for (const text of [
    "Austin, TX · Remote",
    "C2C",
    "W2",
    "$70–$75/hr · from the posting",
    "Acme Analytics · Direct employer",
  ]) {
    expect(card.textContent).toContain(text);
  }
  expect(within(card).getByRole("button", { name: "Save Senior Data Engineer" })).toBeTruthy();
});

it("says Pay not stated when the rate is not known", () => {
  expect(renderCard(toCard(makeJob({ pay: null }))).textContent).toContain("Pay not stated");
});

it("shows the backend's match number and word, or a preferences hint when there is none", () => {
  const fit = { score: 86, label: "excellent" as const, reasons: [] };
  expect(renderCard(toCard(makeJob({ fit }))).textContent).toContain("Match 86 · Excellent");
  cleanup();
  const card = renderCard();
  expect(
    within(card).getByRole("link", { name: "Set your preferences to see how well jobs fit" }),
  ).toBeTruthy();
});
