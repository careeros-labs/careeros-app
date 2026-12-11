import { cleanup, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import type { CompanyOutKind } from "@careeros/api-client";
import { afterEach, expect, it, vi } from "vitest";

import { JOBS, makeJob, toCard, OPEN_TO_YOU_RULE } from "../../mocks/jobs";
import { JobCard } from "./job-card";

afterEach(cleanup);

type Floors = { amount: string; currency: string; period: string; tax_term: string }[];

function renderCard(job = toCard(makeJob()), extra: { floors?: Floors; compact?: boolean } = {}) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <JobCard job={job} detailsHref={`/jobs/${job.id}`} {...extra} />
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
    "Acme Analytics · Employer",
  ]) {
    expect(card.textContent).toContain(text);
  }
  expect(within(card).getByRole("button", { name: "Save Senior Data Engineer" })).toBeTruthy();
});

it("says Pay not stated when the rate is not known", () => {
  expect(renderCard(toCard(makeJob({ pay: null }))).textContent).toContain("Pay not stated");
});

it("shows the backend's match number and word; without one the card adds no preferences link", () => {
  const fit = { score: 86, label: "excellent" as const, reasons: [] };
  expect(renderCard(toCard(makeJob({ fit }))).textContent).toContain("Match 86 · Excellent");
  cleanup();
  // The Jobs page says it once above the cards (owner's screenshot: it repeated on every card).
  expect(renderCard().textContent).not.toContain("Set your preferences");
});

it("says a job is not open to you, with the posting's words, not a preferences hint", () => {
  const open_to_you = {
    ...OPEN_TO_YOU_RULE,
    state: "not_open" as const,
    reason: "The posting limits hiring.",
    quote: "US citizens only",
  };
  // The API still sends the capped Low fit; the card shows the refusal in its place.
  const low = { score: 40, label: "low" as const, reasons: [] };
  const card = renderCard(toCard(makeJob({ fit: low, open_to_you })));
  expect(card.textContent).toContain("Not open to you: “US citizens only”");
  expect(card.textContent).not.toContain("Set your preferences");
  expect(card.textContent).not.toContain("Low");
  cleanup();
  const noQuote = { ...open_to_you, quote: null };
  expect(renderCard(toCard(makeJob({ fit: null, open_to_you: noQuote }))).textContent).toContain(
    "Not open to you: The posting limits hiring.",
  );
});

const company = (kind: CompanyOutKind) => ({
  id: "0193b0a0-0000-7000-8000-00000000c009",
  name: "Example Bank",
  kind,
  kind_quote: null,
});

it("names every company kind in words, and adds nothing for an unknown kind", () => {
  const kinds: [CompanyOutKind, string][] = [
    ["employer", "Example Bank · Employer"],
    ["staffing_agency", "Example Bank · Staffing agency"],
    ["consulting", "Example Bank · Consulting"],
    ["prime_vendor", "Example Bank · Prime vendor"],
    ["implementation_partner", "Example Bank · Implementation partner"],
  ];
  for (const [kind, line] of kinds) {
    expect(renderCard(toCard(makeJob({ company: company(kind) }))).textContent).toContain(line);
    cleanup();
  }
  const unknown = renderCard(toCard(makeJob({ company: company("unknown") })));
  expect(within(unknown).getByText("Example Bank").parentElement?.textContent).toBe("Example Bank");
});

it("shows the company name the page gave when we could not match a company", () => {
  const company_as_given = {
    value: "Sam's Tech Staffing",
    quote: null,
    source: "source_field",
    confidence: 1,
  } as const;
  const card = renderCard(toCard(makeJob({ company: null, company_as_given })));
  expect(card.textContent).toContain("Sam's Tech Staffing · Company (as the page says)");
  cleanup();
  expect(renderCard(toCard(makeJob({ company: null }))).textContent).toContain(
    "Company not stated",
  );
});

it("warns with an icon and words, louder for high than for check, and never hides the job", () => {
  const card = renderCard(toCard(JOBS[1]!));
  const warnings = within(card).getByRole("list", { name: "Warnings" });
  const [high, check] = within(warnings).getAllByRole("listitem");
  expect(high?.textContent).toBe("Be careful: Asks for a fee");
  expect(check?.textContent).toBe("Check: Wants to talk only on a chat app");
  expect(high?.querySelector("svg")).toBeTruthy();
  expect(check?.querySelector("svg")).toBeTruthy();
  expect(high?.className).toContain("text-danger");
  expect(check?.className).not.toContain("text-danger");
  expect(card.textContent).not.toMatch(/fraud|scam/i);
  expect(within(card).getByRole("heading", { name: "Java Backend Developer" })).toBeTruthy();
});

it("shows no warnings list when the job has no flags", () => {
  expect(within(renderCard()).queryByRole("list", { name: "Warnings" })).toBeNull();
});

it("links Apply to the employer's site in a new tab, and only for http(s) addresses", () => {
  const apply = within(renderCard()).getByRole("link", { name: "Apply to Senior Data Engineer" });
  expect(apply.getAttribute("href")).toBe("https://jobs.example.com/acme/apply/1");
  expect(apply.getAttribute("target")).toBe("_blank");
  expect(apply.getAttribute("rel")).toBe("noopener noreferrer nofollow");
  cleanup();
  const card = renderCard(toCard(makeJob({ apply_url: "javascript:alert(1)" })));
  expect(within(card).queryByRole("link", { name: /Apply/ })).toBeNull();
  expect(card.textContent).not.toContain("Apply");
});

it("shows the posting's own workplace words and says where they came from", () => {
  const card = renderCard(toCard(makeJob({ workplace_quote: "Remote - United States" })));
  expect(card.textContent).toContain("Austin, TX · Remote - United States · from the posting");
});

it("shows two warnings with the same code, each once, without a React key clash", () => {
  const errors = vi.spyOn(console, "error").mockImplementation(() => {});
  const fee = { code: "asks_fee", level: "high", quote: "" } as const;
  const card = renderCard(
    toCard(
      makeJob({
        quality_flags: [
          { ...fee, reason: "Asks for a fee", quote: "Pay $200 to start." },
          { ...fee, reason: "Asks for a training fee", quote: "Training costs $99." },
        ],
      }),
    ),
  );
  const warnings = within(card).getByRole("list", { name: "Warnings" });
  expect(
    within(warnings)
      .getAllByRole("listitem")
      .map((li) => li.textContent),
  ).toEqual(["Be careful: Asks for a fee", "Be careful: Asks for a training fee"]);
  expect(errors.mock.calls.flat().join(" ")).not.toMatch(/same key/);
  errors.mockRestore();
});

it("v3_names_the_end_client_and_compares_the_rate_with_your_floor_for_its_own_tax_term", () => {
  const client = {
    value: "Example Bank",
    quote: "Our client",
    source: "rules" as const,
    confidence: 0.8,
  };
  const floors: Floors = [
    { amount: "65", currency: "USD", period: "hour", tax_term: "c2c" },
    { amount: "90", currency: "USD", period: "hour", tax_term: "1099" },
  ];
  const card = renderCard(toCard(makeJob({ end_client: client })), { floors });
  expect(card.textContent).toContain("Client: Example Bank");
  expect(card.textContent).toContain("$5–$10 above your C2C floor of $65/hr");
  expect(card.textContent).not.toContain("1099 floor"); // the job offers no 1099
  cleanup();
  expect(renderCard().textContent).not.toContain("Client:");
});

it("v3_marks_each_judged_fact_and_says_why_but_compact_drops_the_why_line", () => {
  const fit = {
    score: 72,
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
  const job = toCard(makeJob({ fit }));
  let card = renderCard(job);
  expect(card.textContent).toContain("Match facts: title match, workplace miss");
  expect(card.textContent).toContain("On-site; you asked for remote. · The title matches.");
  cleanup();
  card = renderCard(job, { compact: true });
  expect(card.textContent).toContain("Match facts: title match, workplace miss");
  expect(card.textContent).not.toContain("On-site; you asked for remote.");
});

it("v3_a_long_why_line_shows_two_reasons_and_counts_the_rest", () => {
  const facts = ["title", "skills", "pay", "level"] as const;
  const reasons = facts.map((fact, i) => ({
    fact,
    status: "check" as const,
    text: `Reason ${i + 1}.`,
  }));
  const fit = { score: 60, label: "good" as const, reasons };
  const card = renderCard(toCard(makeJob({ fit })));
  expect(card.textContent).toContain("Reason 1. · Reason 2. · and 2 more");
  expect(card.textContent).not.toContain("Reason 3.");
});

it("v3_the_why_line_names_a_miss_first_even_when_the_api_lists_it_last", () => {
  const reasons = [
    { fact: "title" as const, status: "match" as const, text: "The title matches." },
    { fact: "skills" as const, status: "match" as const, text: "Your skills match." },
    { fact: "pay" as const, status: "miss" as const, text: "Pay is below your floor." },
  ];
  const card = renderCard(toCard(makeJob({ fit: { score: 70, label: "good" as const, reasons } })));
  expect(card.textContent).toContain("Pay is below your floor. · The title matches. · and 1 more");
});

it("puts the rate first and marks contract-to-hire only when the API says so", () => {
  const plain = renderCard();
  expect(plain.textContent?.startsWith("$70–$75/hr")).toBe(true);
  expect(within(plain).queryByText("C2H")).toBeNull();
  cleanup();
  const job = toCard(makeJob({ employment_type: { value: ["contract_to_hire"], quote: "C2H" } }));
  const card = renderCard(job);
  expect(card.textContent?.startsWith("$70–$75/hr")).toBe(true);
  expect(within(card).getByText("C2H")).toBeTruthy();
});

it("set_b_shows_the_company_letter_tile_and_colours_the_fit_by_its_band_with_the_word", () => {
  const card = renderCard(toCard(makeJob({ fit: { score: 86, label: "excellent", reasons: [] } })));
  const tile = card.querySelector("span[aria-hidden]") as HTMLElement;
  expect(tile.textContent).toBe("AA");
  const fit = within(card).getByText("86 · Excellent").parentElement as HTMLElement;
  expect(fit.style.color).toBe("var(--h-blue)");
  cleanup();
  const low = renderCard(toCard(makeJob({ fit: { score: 40, label: "low", reasons: [] } })));
  expect((within(low).getByText("40 · Low").parentElement as HTMLElement).style.color).toBe(
    "var(--h-slate)",
  );
});
