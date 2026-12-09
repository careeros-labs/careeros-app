import { act, cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { makeJob, toCard } from "../../mocks/jobs";
import { server } from "../../mocks/test-server";
import { JobCard } from "./job-card";
import { JobRow } from "./job-row";

const NOW = new Date("2026-12-09T15:00:00Z");
// The mock API answers the card's own lookups (profile, preferences); this file adds nothing to it.
void server;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function minutesAgo(minutes: number): string {
  return new Date(NOW.getTime() - minutes * 60_000).toISOString();
}

const vendorJob = toCard(
  makeJob({
    from_mail: {
      vendors: 3,
      vendor_names: ["Arjun Rao", "Lina Park", "Meera Shah"],
      first_arrived_at: minutesAgo(12),
      alert_only: false,
    },
  }),
);

function renderCard(job = vendorJob) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <JobCard job={job} detailsHref={`/jobs/${job.id}`} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return screen.getByRole("article", { name: job.title });
}

it("says a mail job came from mail, how many vendors sent it and when the first arrived", () => {
  const card = renderCard();
  expect(card.textContent).toContain("From mail · 3 vendors · arrived 12 min ago");
  expect(screen.getByTitle("Sent by Arjun Rao, Lina Park, Meera Shah")).toBeTruthy();
});

it("keeps the arrival time live", () => {
  const card = renderCard();
  act(() => {
    vi.advanceTimersByTime(60 * 60_000);
  });
  expect(card.textContent).toContain("arrived 1 h ago");
});

it("names one vendor in the singular and an alert-only job as alert mail", () => {
  const one = toCard(
    makeJob({
      from_mail: {
        vendors: 1,
        vendor_names: ["Arjun Rao"],
        first_arrived_at: minutesAgo(0),
        alert_only: false,
      },
    }),
  );
  expect(renderCard(one).textContent).toContain("From mail · 1 vendor · arrived just now");
  cleanup();
  const alert = toCard(
    makeJob({
      from_mail: {
        vendors: 0,
        vendor_names: [],
        first_arrived_at: minutesAgo(3 * 24 * 60),
        alert_only: true,
      },
    }),
  );
  expect(renderCard(alert).textContent).toContain("From a job alert mail · arrived 3 days ago");
});

it("says whether an alert job's own page was read", () => {
  const alertMail = {
    vendors: 0,
    vendor_names: [],
    first_arrived_at: minutesAgo(3 * 24 * 60),
  };
  const read = toCard(makeJob({ from_mail: { ...alertMail, alert_only: false, page: "read" } }));
  expect(renderCard(read).textContent).toContain(
    "From a job alert mail · page read · arrived 3 days ago",
  );
  cleanup();
  const notReadable = toCard(
    makeJob({ from_mail: { ...alertMail, alert_only: true, page: "not_readable" } }),
  );
  expect(renderCard(notReadable).textContent).toContain(
    "From a job alert mail · page not readable · arrived 3 days ago",
  );
});

it("shows nothing about mail for other jobs, and the line in a list row too", () => {
  expect(renderCard(toCard(makeJob())).textContent).not.toContain("From mail");
  cleanup();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <JobRow job={vendorJob} href="/jobs/x" selected={false} onPick={() => {}} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.getByRole("link").textContent).toContain(
    "From mail · 3 vendors · arrived 12 min ago",
  );
});
