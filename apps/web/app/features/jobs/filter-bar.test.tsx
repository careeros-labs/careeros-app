import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FilterBar } from "./filter-bar";
import type { JobFilters } from "./filters";

afterEach(cleanup);

function bar(filters: JobFilters = {}, lead: "tax" | "level" = "tax") {
  const onChange = vi.fn<(changed: JobFilters) => void>();
  render(<FilterBar filters={filters} onChange={onChange} lead={lead} />);
  return onChange;
}

const top = () => screen.getByRole("group", { name: "Quick filters" });

describe("Filter bar", () => {
  it("f3_top_row_is_short_tax_terms_remote_posted_and_filters", () => {
    bar();
    const names = within(top())
      .getAllByRole("button")
      .map((b) => b.textContent);
    expect(names).toEqual(["C2C", "W2", "1099", "Remote", "Filters"]);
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
});
