import { describe, expect, it } from "vitest";

import {
  CHIPS,
  type JobFilters,
  defaultSearchName,
  describeFilters,
  hasFilters,
  readFilters,
  toggleValue,
  writeFilters,
} from "./filters";
import { savedFilters } from "./save-search";

describe("job filters in the URL", () => {
  it("writes every filter to the URL and reads the same filters back", () => {
    const filters: JobFilters = {
      q: "python",
      location: "Austin, TX",
      workplace: ["remote", "hybrid"],
      employment_type: ["contract"],
      tax_terms: ["c2c", "1099"],
      posted_within: 3,
    };
    const url = writeFilters(filters, new URLSearchParams());
    expect(url.toString()).toBe(
      "q=python&location=Austin%2C+TX&workplace=remote&workplace=hybrid&employment_type=contract&tax_terms=c2c&tax_terms=1099&posted_within=3",
    );
    expect(readFilters(url)).toEqual(filters);
  });

  it("srch01_keeps_the_new_filters_in_the_URL_and_off_saved_searches", () => {
    const filters: JobFilters = {
      max_years: 3,
      max_education: "bachelor",
      no_clearance: true,
      company_kind: ["employer"],
      city: "Austin",
      state: "TX",
      country: "US",
      hide_unknown: true,
    };
    const url = writeFilters(filters, new URLSearchParams());
    expect(readFilters(url)).toEqual(filters);
    expect(
      readFilters(new URLSearchParams("max_years=99&max_education=phd&company_kind=x")),
    ).toEqual({});
    expect(hasFilters({ hide_unknown: true })).toBe(true);
    // A saved search has no such filters yet; the API refuses extra fields.
    expect(savedFilters({ ...filters, q: "go" })).toEqual({
      q: "go",
      workplace: undefined,
      employment_type: undefined,
      tax_terms: undefined,
      level: undefined,
    });
  });

  it("keeps the view and the open job when the filters change", () => {
    const url = writeFilters({ tax_terms: ["w2"] }, new URLSearchParams("view=cards&job=j1&q=old"));
    expect(url.toString()).toBe("view=cards&job=j1&tax_terms=w2");
  });

  it("drops values it does not know instead of crashing", () => {
    const url = new URLSearchParams(
      "tax_terms=bogus&tax_terms=c2c&tax_terms=c2c&workplace=REMOTE&posted_within=5&employment_type=&q=%20%20",
    );
    expect(readFilters(url)).toEqual({ tax_terms: ["c2c"] });
    expect(readFilters(new URLSearchParams("posted_within=abc"))).toEqual({});
  });

  it("cuts search text to the length the API accepts", () => {
    const filters = readFilters(
      new URLSearchParams({ q: "a".repeat(250), location: "b".repeat(150) }),
    );
    expect(filters.q).toHaveLength(200);
    expect(filters.location).toHaveLength(100);
  });

  it("toggles one value in a list and knows when any filter is on", () => {
    expect(toggleValue(["c2c"], "w2")).toEqual(["c2c", "w2"]);
    expect(toggleValue(["c2c", "w2"], "c2c")).toEqual(["w2"]);
    expect(toggleValue(undefined, "c2c")).toEqual(["c2c"]);
    expect(hasFilters({})).toBe(false);
    expect(hasFilters({ tax_terms: [] })).toBe(false);
    expect(hasFilters({ posted_within: 7 })).toBe(true);
  });

  it("describes the filters in a few words, for a saved search's name", () => {
    expect(
      describeFilters({
        q: "python",
        tax_terms: ["c2c"],
        employment_type: ["contract"],
        workplace: ["remote", "hybrid"],
        location: "Austin, TX",
        posted_within: 7,
      }),
    ).toBe("python · C2C · Contract · Remote · Hybrid · Austin, TX · Last 7 days");
    expect(describeFilters({ posted_within: 1 })).toBe("Last 1 day");
    expect(describeFilters({})).toBe("All jobs");
  });

  it("cuts a long default name at a word to fit the API's 100 characters", () => {
    const q = "senior data engineer python spark airflow ".repeat(5).trim();
    const name = defaultSearchName({ q, tax_terms: ["c2c"] });
    expect(name.length).toBeLessThanOrEqual(100);
    expect(name.endsWith("…")).toBe(true);
    expect(q.startsWith(name.slice(0, -1))).toBe(true);
    expect(q[name.length - 1]).toBe(" ");
    expect(defaultSearchName({ q: "python" })).toBe("python");
  });
});

describe("search chips (CO-SRCH-02)", () => {
  it("reads, writes and names the OPT/CPT and non-profit chips", () => {
    const filters: JobFilters = { opt_cpt_ok: true, nonprofit: true };
    const url = writeFilters(filters, new URLSearchParams());
    expect(url.toString()).toBe("opt_cpt_ok=true&nonprofit=true");
    expect(readFilters(url)).toEqual(expect.objectContaining(filters));
    expect(describeFilters(filters)).toBe("OPT/CPT welcome · Non-profit or cap-exempt");
  });

  it("writes an on chip as true, leaves an off chip out, and reads them back", () => {
    const filters: JobFilters = { q: "data", sponsors_visa: true, hide_ghost: true };
    const url = writeFilters({ ...filters, hide_staffing: false }, new URLSearchParams());
    expect(url.toString()).toBe("q=data&sponsors_visa=true&hide_ghost=true");
    expect(readFilters(url)).toEqual(
      expect.objectContaining({ q: "data", sponsors_visa: true, hide_ghost: true }),
    );
    expect(readFilters(url).hide_staffing).toBeUndefined();
    expect(describeFilters(filters)).toBe("data · Sponsors visas · Hide likely ghost jobs");
  });

  it("never sends chips with a saved search (its alerts run without them)", () => {
    expect(
      savedFilters({ q: "data", tax_terms: ["c2c"], hide_applied: true, sponsors_visa: true }),
    ).toEqual({ q: "data", tax_terms: ["c2c"] });
    // Every chip, from the address: the API refuses unknown keys with a 422.
    const all = readFilters(new URLSearchParams(Object.keys(CHIPS).map((k) => [k, "true"])));
    const saved = savedFilters({ ...all, q: "data" });
    for (const key of Object.keys(CHIPS)) expect(saved).not.toHaveProperty(key);
  });
});

describe("quality sort (CO-ING-06)", () => {
  it("writes and reads sort=quality, drops a sort it does not know, and is not a filter", () => {
    const url = writeFilters({ q: "data", sort: "quality" }, new URLSearchParams());
    expect(url.toString()).toBe("q=data&sort=quality");
    expect(readFilters(url).sort).toBe("quality");
    expect(readFilters(new URLSearchParams("sort=match")).sort).toBe("match");
    expect(readFilters(new URLSearchParams("sort=best")).sort).toBeUndefined();
    expect(hasFilters({ sort: "quality" })).toBe(false);
    expect(describeFilters({ q: "data", sort: "quality" })).toBe("data");
  });

  it("never sends the sort with a saved search (its alerts list new jobs)", () => {
    expect(savedFilters({ q: "data", sort: "quality" })).toEqual({ q: "data" });
  });
});
