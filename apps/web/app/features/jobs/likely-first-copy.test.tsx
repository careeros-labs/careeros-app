import type { OpeningCopyOut, OpeningOriginOut } from "@careeros/api-client";
import { screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { LIKELY_FIRST_COPY, makeJob } from "../../mocks/jobs";
import { openJobs, server } from "./test-setup";

const other: OpeningCopyOut = {
  job_id: "0193b0a0-0000-7000-8000-00000000b001",
  match: "req",
  source_kind: "vendor_mail",
  poster: "Lina Park",
  pay: null,
  tax_terms: [],
  first_seen_at: "2026-12-10T09:00:00Z",
};

function showGuess(answer: OpeningOriginOut) {
  const job = makeJob({ same_opening: [other] });
  const asked: string[] = [];
  server.use(
    http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)),
    http.get(`/api/v1/jobs/${job.id}/likely-first-copy`, () => {
      asked.push(job.id);
      return HttpResponse.json(answer);
    }),
  );
  openJobs(`/jobs/${job.id}`);
  return asked;
}

describe("Likely closest to the client", () => {
  it("names the vendor with its plain reasons and says it is a guess", async () => {
    showGuess(LIKELY_FIRST_COPY);

    const card = await screen.findByRole("region", {
      name: "Likely closest to the client (a guess)",
    });
    expect(card.textContent).toContain(
      "Arjun Rao: arrived first; most complete text: 7 lines other copies repeat;" +
        " highest rate seen: $65/hr C2C.",
    );
    expect(card.textContent).toContain("Highest rate seen: $65/hr C2C, $50/hr W2.");
    expect(card.textContent).toContain(
      "Why a guess: mail can arrive late, and vendors also copy from job boards.",
    );
  });

  it("says there is no clear first copy when the signals disagree", async () => {
    showGuess({ ...LIKELY_FIRST_COPY, likely_first: null, reasons: [] });

    const card = await screen.findByRole("region", {
      name: "Likely closest to the client (a guess)",
    });
    expect(card.textContent).toContain("No clear first copy: the signs disagree or are too weak.");
    expect(card.textContent).not.toContain("Arjun Rao");
  });

  it("shows nothing for a single vendor copy", async () => {
    const asked = showGuess({ ...LIKELY_FIRST_COPY, copies: 1, likely_first: null, reasons: [] });

    await screen.findByRole("region", { name: /Same opening from/ });
    await waitFor(() => expect(asked).toHaveLength(1));
    expect(screen.queryByRole("region", { name: /Likely closest/ })).toBeNull();
  });
});
