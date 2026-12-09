import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { JOBS, searchPage } from "../../mocks/jobs";
import { openJobs, searchReturns } from "./test-setup";

describe("Search tips by the Jobs search box", () => {
  it("opens on a click and explains the search language in plain words", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");

    const tips = await screen.findByRole("group", { name: "Search tips" });
    const summary = within(tips).getByText("Search tips");
    expect(tips.hasAttribute("open")).toBe(false);
    fireEvent.click(summary);
    expect(tips.hasAttribute("open")).toBe(true);

    const text = tips.textContent ?? "";
    expect(text).toContain('"data engineer"');
    expect(text).toContain("python OR golang");
    expect(text).toContain("-senior");
    expect(text).toContain("company:acme");
    expect(text).toContain("title:lead");
    expect(text).toContain("skill:kubernetes");
    expect(text).toContain('company:"Example Bank"');
    expect(text).toMatch(/Plain words alone.* one phrase/);
    expect(text).toMatch(/each word can be anywhere/);
  });
});
