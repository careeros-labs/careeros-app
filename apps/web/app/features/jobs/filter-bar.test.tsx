import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FilterBar } from "./filter-bar";
import type { JobFilters } from "./filters";

afterEach(cleanup);

const FLOOR = { amount: "65", period: "hour" } as const;

function bar(
  filters: JobFilters = {},
  lead: "tax" | "level" = "tax",
  floor?: { amount: string; period: "hour" | "year" },
) {
  const onChange = vi.fn<(changed: JobFilters) => void>();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <FilterBar filters={filters} onChange={onChange} lead={lead} floor={floor} />
    </QueryClientProvider>,
  );
  return onChange;
}

const top = () => screen.getByRole("group", { name: "Quick filters" });

describe("Filter bar", () => {
  it("f3_top_row_is_short_tax_terms_remote_posted_and_filters", () => {
    bar();
    const names = within(top())
      .getAllByRole("button")
      .map((b) => b.textContent);
    // Filters comes first: on a phone the row scrolls sideways and it must never be off screen.
    expect(names).toEqual(["Filters", "C2C", "W2", "1099", "Remote"]);
    expect(within(top()).getByRole("combobox", { name: "Posted within" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "More filters" })).toBeNull();
  });

  it("f3_a_student_sees_entry_level_instead_of_tax_terms", () => {
    const onChange = bar({}, "level");
    expect(within(top()).queryByRole("button", { name: "C2C" })).toBeNull();
    fireEvent.click(within(top()).getByRole("button", { name: "Entry level" }));
    expect(onChange).toHaveBeenCalledWith({ level: ["internship", "entry_level", "junior"] });
  });

  it("f3_filters_opens_the_rest_and_counts_what_is_on_there", () => {
    const onChange = bar({
      hide_staffing: true,
      employment_type: ["contract"],
      workplace: ["remote"],
    });
    const button = within(top()).getByRole("button", { name: "Filters (2)" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(button);
    const more = screen.getByRole("region", { name: "More filters" });
    fireEvent.click(within(more).getByRole("button", { name: "Likely ghost jobs" }));
    expect(onChange).toHaveBeenCalledWith({ hide_ghost: true });
  });

  it("co_srch_02_opt_cpt_and_non_profit_are_job_terms_chips_and_pills", () => {
    const onChange = bar({ nonprofit: true });
    fireEvent.click(within(top()).getByRole("button", { name: "Filters (1)" }));
    const more = screen.getByRole("region", { name: "More filters" });
    fireEvent.click(within(more).getByRole("button", { name: "OPT/CPT welcome" }));
    expect(onChange).toHaveBeenCalledWith({ opt_cpt_ok: true });
    fireEvent.click(screen.getByRole("button", { name: /Remove Non-profit or cap-exempt/ }));
    expect(onChange).toHaveBeenCalledWith({ nonprofit: undefined });
  });

  it("f3_each_active_filter_shows_as_a_pill_that_removes_it", () => {
    const onChange = bar({ hide_staffing: true, employment_type: ["contract", "full_time"] });
    const pills = screen.getByRole("list", { name: "Active filters" });
    expect(
      within(pills)
        .getAllByRole("listitem")
        .map((p) => p.textContent),
    ).toEqual(["Contract✕", "Full-time✕", "Hide staffing agencies✕"]);
    fireEvent.click(within(pills).getByRole("button", { name: "Remove Contract" }));
    expect(onChange).toHaveBeenCalledWith({ employment_type: ["full_time"] });
  });

  it("f3_posted_within_is_one_choice", () => {
    const onChange = bar();
    fireEvent.change(within(top()).getByRole("combobox", { name: "Posted within" }), {
      target: { value: "3" },
    });
    expect(onChange).toHaveBeenCalledWith({ posted_within: 3 });
  });

  it("f3_above_my_floor_is_a_top_chip_when_a_floor_is_saved", () => {
    const onChange = bar({}, "tax", FLOOR);
    fireEvent.click(within(top()).getByRole("button", { name: "Above my floor ($65/hr)" }));
    expect(onChange).toHaveBeenCalledWith({ min_rate: 65, min_rate_unit: undefined });
  });

  it("f3_the_floor_chip_turns_the_floor_off_again", () => {
    const onChange = bar({ min_rate: 65 }, "tax", FLOOR);
    const chip = within(top()).getByRole("button", { name: /Above my floor/ });
    expect(chip.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(chip);
    expect(onChange).toHaveBeenCalledWith({ min_rate: undefined, min_rate_unit: undefined });
    expect(screen.queryByRole("list", { name: "Active filters" })).toBeNull();
  });

  it("f3_another_amount_is_a_pill_and_no_floor_means_no_chip", () => {
    const onChange = bar({ min_rate: 80 });
    expect(within(top()).queryByRole("button", { name: /Above my floor/ })).toBeNull();
    const pills = screen.getByRole("list", { name: "Active filters" });
    fireEvent.click(within(pills).getByRole("button", { name: "Remove Above $80/hr" }));
    expect(onChange).toHaveBeenCalledWith({ min_rate: undefined, min_rate_unit: undefined });
  });

  it("f3_a_filter_that_is_not_on_the_top_row_shows_as_a_pill", () => {
    bar({ level: ["internship", "entry_level", "junior"] }, "tax");
    const pills = screen.getByRole("list", { name: "Active filters" });
    expect(within(pills).getByText("Entry level")).toBeTruthy();
    expect(within(top()).getByRole("button", { name: "Filters (1)" })).toBeTruthy();
    cleanup();
    bar({ tax_terms: ["c2c"] }, "level");
    expect(
      within(screen.getByRole("list", { name: "Active filters" })).getByText("C2C"),
    ).toBeTruthy();
  });

  it.each([false, true])(
    "co_legal_02_citizens_only_notice_and_doj_link_show_with_the_chip_on=%s",
    (on) => {
      bar({ no_citizenship_required: on });
      fireEvent.click(within(top()).getByRole("button", { name: /^Filters/ }));
      const notice = screen.getByText(
        "Jobs that say citizens only (this may be unlawful unless required by law).",
        { exact: false },
      );
      const chip = screen.getByRole("button", { name: "No citizenship needed" });
      expect(chip.getAttribute("aria-describedby")).toBe(notice.id);
      expect(screen.getByRole("link", { name: "DOJ IER" }).getAttribute("href")).toBe(
        "https://www.justice.gov/crt/employer-information",
      );
    },
  );

  it("srch01_what_the_job_asks_for_is_in_filters_and_unknown_stays_unless_hidden", () => {
    const onChange = bar();
    fireEvent.click(within(top()).getByRole("button", { name: "Filters" }));
    const more = screen.getByRole("region", { name: "More filters" });
    fireEvent.change(within(more).getByRole("combobox", { name: "Years of experience up to" }), {
      target: { value: "3" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ max_years: 3 });
    fireEvent.change(within(more).getByRole("combobox", { name: "Degree asked up to" }), {
      target: { value: "bachelor" },
    });
    expect(onChange).toHaveBeenLastCalledWith({ max_education: "bachelor" });
    fireEvent.click(within(more).getByRole("button", { name: "No clearance needed" }));
    expect(onChange).toHaveBeenLastCalledWith({ no_clearance: true });
    fireEvent.click(within(more).getByRole("button", { name: "Staffing agency" }));
    expect(onChange).toHaveBeenLastCalledWith({ company_kind: ["staffing_agency"] });
    fireEvent.click(within(more).getByRole("button", { name: "Hide jobs that do not say" }));
    expect(onChange).toHaveBeenLastCalledWith({ hide_unknown: true });
    expect(within(more).getByText(/stays in the list unless you tick this/)).toBeTruthy();
  });

  it("srch01_city_state_and_country_are_pills_that_remove_themselves", () => {
    const onChange = bar({ city: "Austin", state: "TX", country: "US", max_years: 3 });
    const pills = screen.getByRole("list", { name: "Active filters" });
    expect(
      within(pills)
        .getAllByRole("listitem")
        .map((p) => p.textContent),
    ).toEqual(["Up to 3 years✕", "City Austin✕", "State TX✕", "Country US✕"]);
    fireEvent.click(within(pills).getByRole("button", { name: "Remove State TX" }));
    expect(onChange).toHaveBeenCalledWith({ state: undefined });
  });
});
