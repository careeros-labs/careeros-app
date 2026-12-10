import type { OpeningCopyOut, PayOut } from "@careeros/api-client";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeJob } from "../../mocks/jobs";
import { hourlyRange } from "./same-opening";
import { openJobs, server } from "./test-setup";

function hourly(amount: string, currency = "USD"): PayOut {
  return { min: { amount, currency, period: "hour" }, max: null, quote: `$${amount}/hr` };
}

function copy(fields: Partial<OpeningCopyOut>): OpeningCopyOut {
  return {
    job_id: "0193b0a0-0000-7000-8000-00000000b001",
    match: "req",
    source_kind: "vendor_mail",
    poster: "Lina Park",
    pay: null,
    tax_terms: [],
    first_seen_at: new Date(Date.now() - 10 * 60_000).toISOString(),
    ...fields,
  };
}

// This job states $70–$75/hr on C2C or W2 (the mock's default).
function showJob(sameOpening: OpeningCopyOut[]) {
  const job = makeJob({
    same_opening: sameOpening,
    first_seen_at: new Date(Date.now() - 2 * 3_600_000).toISOString(),
  });
  server.use(http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)));
  openJobs(`/jobs/${job.id}`);
}

async function rows() {
  const section = await screen.findByRole("region", { name: /Same opening from/ });
  return within(section)
    .getAllByRole("row")
    .slice(1)
    .map((row) =>
      within(row)
        .getAllByRole("cell")
        .map((cell) => cell.textContent),
    );
}

describe("Same opening", () => {
  it("puts this job and its other copies side by side, with the hourly low and high", async () => {
    showJob([
      copy({ pay: hourly("58"), tax_terms: ["c2c"] }),
      copy({
        job_id: "0193b0a0-0000-7000-8000-00000000b002",
        source_kind: "company_site",
        poster: "Example Bank",
      }),
    ]);

    expect(await rows()).toEqual([
      ["Acme Analytics", "$70–$75/hr", "C2C, W2", "2 h ago"],
      ["Lina Park", "From $58/hr", "C2C", "10 min ago"],
      ["Example Bank", "Not stated", "Not stated", "10 min ago"],
    ]);
    const section = screen.getByRole("region", { name: "Same opening from 3 sources" });
    expect(section.textContent).toContain(
      "Hourly rates from 2 sources: lowest $58/hr, highest $75/hr",
    );
    const link = within(section).getByRole("link", { name: "Company site" });
    expect(link.getAttribute("href")).toBe("/jobs/0193b0a0-0000-7000-8000-00000000b002");
    expect(within(section).getAllByText("Vendor mail")).toHaveLength(1);
  });

  it("says Not stated for an unknown vendor, rate and type, and shows vendor text as text", async () => {
    showJob([copy({ poster: null }), copy({ poster: "<b>Arjun</b> ‮Rao" })]);

    const [, unknown, odd] = await rows();
    expect(unknown?.slice(0, 3)).toEqual(["Not stated", "Not stated", "Not stated"]);
    expect(odd?.[0]).toBe("<b>Arjun</b> ‮Rao");
    expect(screen.getByText("<b>Arjun</b> ‮Rao").tagName).toBe("BDI");
    expect(document.querySelector("td b")).toBeNull();
  });

  it("labels a likely copy and leaves its rate out of the low and high", async () => {
    showJob([
      copy({ pay: hourly("66") }),
      copy({ match: "likely", poster: "Arjun Rao", pay: hourly("40") }),
    ]);

    const section = await screen.findByRole("region", { name: "Same opening from 3 sources" });
    expect(section.textContent).toContain(
      "Hourly rates from 2 sources: lowest $66/hr, highest $75/hr",
    );
    const likely = within(section).getByRole("row", { name: /Arjun Rao/ });
    expect(likely.textContent).toContain(
      "Probably the same opening (same title, client and length)",
    );
    const sure = within(section).getByRole("row", { name: /Lina Park/ });
    expect(sure.textContent).not.toContain("Probably");
  });

  it("says Probably in the heading when every copy is only likely", async () => {
    showJob([copy({ match: "likely", pay: hourly("40") })]);

    const section = await screen.findByRole("region", {
      name: "Probably the same opening from 2 sources",
    });
    expect(section.textContent).not.toContain("Hourly rates");
  });

  it("shows nothing when no other copy is known", async () => {
    showJob([]);
    expect(await screen.findByRole("region", { name: "Contract facts" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: /Same opening/ })).toBeNull();
  });
});

describe("hourlyRange", () => {
  it("compares only hourly rates in one currency, stated by 2 or more sources", () => {
    const yearly: PayOut = {
      min: { amount: "145000", currency: "USD", period: "year" },
      max: null,
      quote: null,
    };
    const [usd, ...others] = hourlyRange([
      hourly("70"),
      yearly,
      hourly("80", "CAD"),
      hourly("62.5"),
      hourly("90", "unknown"),
      hourly("95", "unknown"),
      null,
    ]);
    expect(others).toEqual([]);
    expect(usd?.sources).toBe(2);
    expect(usd?.low.amount).toBe("62.5");
    expect(usd?.high.amount).toBe("70");
  });

  it("gives nothing for one hourly source or only yearly pay", () => {
    const yearly: PayOut = {
      min: { amount: "120000", currency: "USD", period: "year" },
      max: { amount: "150000", currency: "USD", period: "year" },
      quote: null,
    };
    expect(hourlyRange([hourly("70"), yearly, yearly])).toEqual([]);
  });
});
