import type { JobCard } from "@careeros/api-client";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { JOBS, OPEN_TO_YOU_RULE, makeJob, toCard } from "../../mocks/jobs";
import { JobsTable } from "./jobs-table";

afterEach(cleanup);

const NOW = new Date("2026-12-10T12:00:00Z");
const [acme, lakeside] = JOBS.map(toCard) as [JobCard, JobCard];
const scored = toCard(
  makeJob({
    id: "0193b0a0-0000-7000-8000-00000000a009",
    title: "Platform Engineer",
    fit: {
      score: 82,
      label: "good",
      reasons: [
        { fact: "title", status: "match", text: "The title matches." },
        { fact: "workplace", status: "miss", text: "On-site; you asked for remote." },
        { fact: "pay", status: "check", text: "Pay not stated." },
      ],
    },
    pay: {
      min: { amount: "90", currency: "USD", period: "hour" },
      max: { amount: "95", currency: "USD", period: "hour" },
      quote: "$90-95/hr",
    },
  }),
);

function table(
  jobs: JobCard[] = [acme, lakeside, scored],
  onSelect = vi.fn<(id: string, on: boolean) => void>(),
) {
  render(
    <MemoryRouter>
      <JobsTable jobs={jobs} selected={new Set()} onSelect={onSelect} now={NOW} />
    </MemoryRouter>,
  );
  return onSelect;
}

const rows = () => screen.getAllByRole("row").slice(1);
const titles = () => rows().map((r) => within(r).getAllByRole("cell")[1]?.textContent ?? "");

describe("Jobs table, v3", () => {
  it("v3_shows_the_deal_columns_with_real_data_only", () => {
    table();
    const heads = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads).toEqual([
      "Select",
      "Title · end client",
      "Vendor",
      "Tax term",
      "Rate · source",
      "Match",
      "Open to you",
      "Age",
      "Ghost",
      "Details",
    ]);
    const lake = rows().find((r) => r.textContent?.includes("Java Backend Developer"))!;
    expect(lake.textContent).toContain("Example Bank"); // the end client, from the posting
    expect(lake.textContent).toContain("Lakeside Talent Partners"); // a staffing go-between
    expect(lake.textContent).toContain("Not stated"); // no pay: never an invented range
    const ac = rows().find((r) => r.textContent?.includes("Senior Data Engineer"))!;
    expect(ac.textContent).toContain("Direct employer");
    expect(ac.textContent).toContain("$70–$75/hr");
    expect(ac.textContent).toContain("from the posting");
  });

  it("v3_match_is_the_score_with_each_fact_marked_never_invented_parts", () => {
    table();
    const row = rows().find((r) => r.textContent?.includes("Platform Engineer"))!;
    expect(row.textContent).toContain("82");
    // Read out as words; the coloured marks are decoration only.
    expect(
      within(row).getByText("Match facts: title match, workplace miss, pay check"),
    ).toBeTruthy();
  });

  it("v3_a_job_not_open_to_you_has_no_match_number", () => {
    const closed = {
      ...scored,
      open_to_you: {
        ...OPEN_TO_YOU_RULE,
        state: "not_open" as const,
        reason: "US citizens only",
        quote: "US citizens only",
      },
    };
    table([closed]);
    const row = rows()[0]!;
    expect(row.textContent).not.toContain("82");
    expect(row.textContent).toContain("Not open to you");
  });

  it("v3_sorts_by_a_header_and_flips_on_a_second_click", () => {
    table();
    const rate = screen.getByRole("button", { name: "Sort by Rate · source" });
    fireEvent.click(rate);
    expect(
      screen.getByRole("columnheader", { name: /Rate · source/ }).getAttribute("aria-sort"),
    ).toBe("descending");
    // Highest pay first; a job that states no pay goes last.
    expect(titles()[0]).toContain("Platform Engineer");
    expect(titles().at(-1)).toContain("Java Backend Developer");
    fireEvent.click(rate);
    expect(titles()[0]).toContain("Senior Data Engineer");
  });

  it("v3_a_row_expands_to_show_why_and_the_job_s_honesty_line", () => {
    table();
    const row = rows().find((r) => r.textContent?.includes("Platform Engineer"))!;
    const toggle = within(row).getByRole("button", { name: "Details for Platform Engineer" });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText("On-site; you asked for remote.")).toBeTruthy();
  });

  it("v3_each_row_can_be_selected", () => {
    const onSelect = table();
    fireEvent.click(screen.getByRole("checkbox", { name: "Select Platform Engineer" }));
    expect(onSelect).toHaveBeenCalledWith(scored.id, true);
  });

  it("v3_keys_j_k_move_the_open_row_x_selects_it_and_e_expands_it", () => {
    const onOpen = vi.fn<(id: string) => void>();
    const onSelect = vi.fn<(id: string, on: boolean) => void>();
    render(
      <MemoryRouter>
        <JobsTable
          jobs={[acme, lakeside, scored]}
          selected={new Set()}
          onSelect={onSelect}
          now={NOW}
          current={lakeside.id}
          onOpen={onOpen}
        />
      </MemoryRouter>,
    );
    fireEvent.keyDown(document.body, { key: "j" });
    expect(onOpen).toHaveBeenLastCalledWith(scored.id);
    fireEvent.keyDown(document.body, { key: "k" });
    expect(onOpen).toHaveBeenLastCalledWith(acme.id);
    fireEvent.keyDown(document.body, { key: "x" });
    expect(onSelect).toHaveBeenCalledWith(lakeside.id, true);
    fireEvent.keyDown(document.body, { key: "e" });
    expect(
      screen
        .getByRole("button", { name: `Details for ${lakeside.title}` })
        .getAttribute("aria-expanded"),
    ).toBe("true");
  });
});
