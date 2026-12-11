import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOBS, makeJob, searchPage } from "../../mocks/jobs";
import { openJobs, searchReturns, server } from "./test-setup";

const [acme, lakeside, northwind] = JOBS as [(typeof JOBS)[0], (typeof JOBS)[0], (typeof JOBS)[0]];

function address() {
  return screen.getByRole("status", { name: "Address" }).textContent ?? "";
}

function rows() {
  return within(screen.getByRole("list", { name: "Jobs" })).getAllByRole("link");
}

function showJob(job: typeof acme) {
  server.use(http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)));
}

// The key goes to the focused element, as in a browser.
function pressKey(key: string) {
  fireEvent.keyDown(document.activeElement ?? document.body, { key });
}

describe("Jobs list", () => {
  it("lists the jobs as links and tells the screen reader about how many there are", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");

    expect(await screen.findByText("About 3 jobs")).toBeTruthy();
    // <output> is a polite live region.
    expect(screen.getByText("About 3 jobs").tagName).toBe("OUTPUT");
    expect(rows().map((row) => row.querySelector("bdi")?.textContent)).toEqual([
      "Senior Data Engineer",
      "Java Backend Developer",
      "Analytics Manager",
    ]);
  });

  it("shows only facts the API knows on each row", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");
    const [first, second, third] = rows().map((row) => row.textContent ?? "");

    expect(first).toContain("$70–$75/hr · from the posting");
    expect(first).toContain("Acme Analytics · Employer");
    expect(first).toContain("C2C");
    expect(second).toContain("Pay not stated");
    expect(second).toContain("Staffing agency");
    // A warning never hides the job: the row stays, with the reason in words.
    expect(second).toContain("Be careful: Asks for a fee");
    expect(second).toContain("Check: Wants to talk only on a chat app");
    expect(second).toContain("Hybrid, 3 days a week in Dallas · from the posting");
    expect(first).not.toContain("Be careful");
    expect(second).toContain("Found");
    // Unknown kind and unknown tax terms show nothing; the match only when there is one.
    expect(third).not.toContain("Unknown");
    // The why line may say "didn't say C2C or W2"; the tag list itself must be absent.
    expect(within(rows()[2]!).queryByRole("list", { name: "Tax terms" })).toBeNull();
    expect(third).toContain("84 · Good");
    expect(first).not.toContain("Good");
    expect(within(rows()[2]!).getByText("Closed")).toBeTruthy();
    expect(third).toContain("$145k–$160k/yr");
  });

  it("opens the picked job beside the list, marks the row and moves focus to its title", async () => {
    searchReturns(searchPage(JOBS));
    showJob(lakeside);
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");

    fireEvent.click(rows()[1]!);

    const heading = await screen.findByRole("heading", { level: 2, name: lakeside.title });
    expect(address()).toBe(`/jobs?open=${lakeside.id}`);
    expect(rows()[1]!.getAttribute("aria-current")).toBe("true");
    expect(rows()[0]!.getAttribute("aria-current")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(heading));
    const facts = screen.getByRole("region", { name: "Contract facts" });
    expect(within(facts).getByText("Pay").nextElementSibling?.textContent).toBe("Not stated");
  });

  it("J and K move through the jobs, O opens one and S saves the chosen job", async () => {
    searchReturns(searchPage(JOBS));
    const saved: unknown[] = [];
    server.use(
      http.post("/api/v1/applications", async ({ request }) => {
        saved.push(await request.json());
        return HttpResponse.json({}, { status: 201 });
      }),
    );
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");

    pressKey("j");
    pressKey("j");
    pressKey("k");
    expect(document.activeElement).toBe(rows()[0]);

    pressKey("j");
    pressKey("s");
    expect(await screen.findByText("Saved to Applications.")).toBeTruthy();
    expect(saved).toEqual([{ job_id: lakeside.id }]);

    pressKey("o");
    expect(address()).toContain(lakeside.id);
  });

  it("P opens Pass for the chosen job, and does nothing while typing or with Ctrl", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");

    pressKey("j");
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "p", ctrlKey: true });
    expect(screen.queryByRole("group", { name: /not for you/ })).toBeNull();
    const search = screen.getAllByRole("searchbox")[0] ?? screen.getAllByRole("textbox")[0];
    fireEvent.keyDown(search as Element, { key: "p" });
    expect(screen.queryByRole("group", { name: /not for you/ })).toBeNull();

    pressKey("p");
    expect(screen.getByRole("group", { name: `Why is ${acme.title} not for you?` })).toBeTruthy();
  });

  it("puts each pressed filter into the URL and the search", async () => {
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs?q=python");
    await screen.findByText("About 3 jobs");

    const c2c = within(screen.getByRole("group", { name: "Quick filters" })).getByRole("button", {
      name: "C2C",
    });
    expect(c2c.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(c2c);
    fireEvent.click(screen.getByRole("button", { name: "Remote" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Posted within" }), {
      target: { value: "3" },
    });

    await waitFor(() =>
      expect(address()).toBe("/jobs?q=python&workplace=remote&tax_terms=c2c&posted_within=3"),
    );
    expect(c2c.getAttribute("aria-pressed")).toBe("true");
    await waitFor(() =>
      expect(asked.at(-1)?.toString()).toBe(
        "q=python&workplace=remote&tax_terms=c2c&posted_within=3&limit=25",
      ),
    );
  });

  it("puts a chip into the URL and the search, and shows the rights note with the citizenship one", async () => {
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs?q=python");
    await screen.findByText("About 3 jobs");

    fireEvent.click(screen.getByRole("button", { name: "Filters" }));
    fireEvent.click(screen.getByRole("button", { name: "Staffing agencies" }));
    fireEvent.click(screen.getByRole("button", { name: "No citizenship needed" }));

    await waitFor(() =>
      expect(address()).toBe("/jobs?q=python&no_citizenship_required=true&hide_staffing=true"),
    );
    await waitFor(() =>
      expect(asked.at(-1)?.toString()).toBe(
        "q=python&no_citizenship_required=true&hide_staffing=true&limit=25",
      ),
    );
    expect(screen.getByRole("link", { name: "DOJ IER" }).getAttribute("href")).toBe(
      "https://www.justice.gov/crt/employer-information",
    );
  });

  it("a click right after clearing the search never brings the old words back", async () => {
    // The router hands click handlers the address of the last render; two changes in one tick
    // (before React re-rendered) must still build on each other, not on the stale address.
    searchReturns(searchPage(JOBS));
    openJobs("/jobs?q=engineer");
    await screen.findByText("About 3 jobs");

    const c2c = within(screen.getByRole("group", { name: "Quick filters" })).getByRole("button", {
      name: "C2C",
    });
    act(() => {
      fireEvent.change(screen.getByRole("searchbox", { name: "Search jobs" }), {
        target: { value: "" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Search" }));
      fireEvent.click(c2c);
    });

    await waitFor(() => expect(address()).toBe("/jobs?tax_terms=c2c"));
  });

  it("a slow search never undoes the clicks made while it waited", async () => {
    // The search waits for a typing pause; its timer fires change() from an old render. Clicks
    // made in the meantime must stay in the address.
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");

    fireEvent.change(screen.getByRole("searchbox", { name: "Search jobs" }), {
      target: { value: "data" },
    });
    const quick = screen.getByRole("group", { name: "Quick filters" });
    fireEvent.click(within(quick).getByRole("button", { name: "C2C" }));
    await waitFor(() => expect(address()).toContain("tax_terms=c2c"));
    fireEvent.click(within(quick).getByRole("button", { name: "W2" }));
    await waitFor(() => expect(address()).toContain("tax_terms=c2c&tax_terms=w2"));

    await waitFor(() => expect(address()).toContain("q=data"), { timeout: 2000 });
    expect(address()).toBe("/jobs?q=data&tax_terms=c2c&tax_terms=w2");
  });

  it("reads the filters back from the URL after a reload", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs?q=python&tax_terms=w2&employment_type=contract&posted_within=7");
    await screen.findByText("About 3 jobs");

    expect(screen.getByRole<HTMLInputElement>("searchbox", { name: "Search jobs" }).value).toBe(
      "python",
    );
    expect(screen.getByRole<HTMLSelectElement>("combobox", { name: "Posted within" }).value).toBe(
      "7",
    );
    fireEvent.click(screen.getByRole("button", { name: "Filters (1)" }));
    for (const name of ["W2", "Contract"]) {
      expect(screen.getByRole("button", { name }).getAttribute("aria-pressed")).toBe("true");
    }
  });

  it("ignores filter values it does not know instead of crashing", async () => {
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs?tax_terms=bogus&posted_within=5&workplace=moon&view=weird");

    expect(await screen.findByText("About 3 jobs")).toBeTruthy();
    expect(asked[0]?.toString()).toBe("limit=25");
  });

  it("searches about 300 ms after typing stops", async () => {
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");

    fireEvent.change(screen.getByRole("searchbox", { name: "Search jobs" }), {
      target: { value: "spark" },
    });
    expect(address()).toBe("/jobs");
    await waitFor(() => expect(address()).toBe("/jobs?q=spark"));
    await waitFor(() => expect(asked.at(-1)?.get("q")).toBe("spark"));
  });

  it("sorts by job quality on request, and Clear filters keeps the sort", async () => {
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs?q=python&tax_terms=c2c");
    await screen.findByText("About 3 jobs");

    fireEvent.click(screen.getByRole("button", { name: "Filters" }));
    const sort = screen.getByRole("group", { name: "Sort" });
    expect(
      within(sort).getByRole("button", { name: "Newest first" }).getAttribute("aria-pressed"),
    ).toBe("true");
    fireEvent.click(within(sort).getByRole("button", { name: "Best quality first" }));

    await waitFor(() => expect(address()).toBe("/jobs?q=python&tax_terms=c2c&sort=quality"));
    await waitFor(() =>
      expect(asked.at(-1)?.toString()).toBe("q=python&tax_terms=c2c&sort=quality&limit=25"),
    );
    fireEvent.click(screen.getAllByRole("button", { name: "Clear filters" })[0]!);
    await waitFor(() => expect(address()).toBe("/jobs?sort=quality"));
    fireEvent.click(within(sort).getByRole("button", { name: "Newest first" }));
    await waitFor(() => expect(address()).toBe("/jobs"));
  });

  it("Best fit first asks for sort=match and says why it cannot run", async () => {
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");
    fireEvent.click(screen.getByRole("button", { name: "Filters" }));
    const sort = screen.getByRole("group", { name: "Sort" });
    server.use(
      http.get("/api/v1/jobs/search", () =>
        HttpResponse.json({ error: { code: "resume_required", message: "" } }, { status: 409 }),
      ),
    );
    fireEvent.click(within(sort).getByRole("button", { name: "Best fit first" }));
    await waitFor(() => expect(address()).toBe("/jobs?sort=match"));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Best fit first needs a resume with text",
    );
    expect(asked.length).toBe(1);
  });

  it("says no jobs match, and Clear filters removes every filter", async () => {
    searchReturns(searchPage([]));
    openJobs("/jobs?tax_terms=c2c&workplace=remote&view=cards");

    expect(await screen.findByText("No jobs match. Try removing a filter.")).toBeTruthy();
    // The one in the empty state; the filter row has the same button.
    fireEvent.click(screen.getAllByRole("button", { name: "Clear filters" }).at(-1)!);
    await waitFor(() => expect(address()).toBe("/jobs?view=cards"));
    expect(await screen.findByText("Search for a job title or skill.")).toBeTruthy();
  });

  it("Show more jobs asks for the next_cursor page and stops when it is null", async () => {
    const second = makeJob({ id: "0193b0a0-0000-7000-8000-00000000a009", title: "Data Analyst" });
    const asked = searchReturns(
      { ...searchPage([acme]), next_cursor: "1", approx_total: 2 },
      searchPage([second]),
    );
    openJobs("/jobs");
    await screen.findByText("About 2 jobs");

    fireEvent.click(screen.getByRole("button", { name: "Show more jobs" }));

    expect(await screen.findByText("Data Analyst")).toBeTruthy();
    expect(asked.at(-1)?.get("cursor")).toBe("1");
    expect(rows()).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Show more jobs" })).toBeNull();
  });

  it("says the jobs could not load and tries again", async () => {
    let calls = 0;
    server.use(
      http.get("/api/v1/jobs/search", () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ error: { code: "upstream_unavailable" } }, { status: 503 })
          : HttpResponse.json(searchPage(JOBS));
      }),
    );
    openJobs("/jobs");

    expect(await screen.findByText("Jobs could not be loaded.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("About 3 jobs")).toBeTruthy();
  });

  it("shows the same jobs as pastel cards in the Cards view", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");

    fireEvent.click(screen.getByRole("button", { name: "Cards" }));

    await waitFor(() => expect(address()).toBe("/jobs?view=cards"));
    const card = screen.getByRole("article", { name: northwind.title });
    expect(card.textContent).toContain("Closed");
    expect(within(card).getByRole("link", { name: `Details for ${northwind.title}` })).toBeTruthy();
  });

  it("says plainly when the account has no access, without offering a retry", async () => {
    server.use(
      http.get("/api/v1/jobs/search", () =>
        HttpResponse.json({ error: { code: "csrf_failed", message: "" } }, { status: 403 }),
      ),
    );
    openJobs("/jobs");

    expect(await screen.findByText("You don't have access to this.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });
});

describe("New since your last visit", () => {
  // The Java job was first seen on 9 Dec; the other two on 7 Dec.
  function lastVisit(since: string | null, count: number) {
    let visits = 0;
    server.use(
      http.post("/api/v1/jobs/visit", () => {
        visits += 1;
        return HttpResponse.json({ since, count });
      }),
    );
    return () => visits;
  }

  it("marks the jobs first seen after the last visit as New, once per opening", async () => {
    const visits = lastVisit("2026-12-08T09:05:00Z", 1);
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");

    await waitFor(() => expect(within(rows()[1]!).queryByText("New")).toBeTruthy());
    expect(within(rows()[0]!).queryByText("New")).toBeNull();
    expect(within(rows()[2]!).queryByText("New")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "C2C" }));
    await waitFor(() => expect(address()).toBe("/jobs?tax_terms=c2c"));
    expect(visits()).toBe(1);
  });

  it("filters to the new jobs and back", async () => {
    lastVisit("2026-12-08T09:05:00Z", 1);
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    const only = await screen.findByRole("button", { name: "New since your last visit (1)" });

    fireEvent.click(only);

    await waitFor(() => expect(address()).toBe("/jobs?since=last_visit"));
    await waitFor(() => expect(asked.at(-1)?.toString()).toBe("since=last_visit&limit=25"));
    expect(only.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(only);
    await waitFor(() => expect(address()).toBe("/jobs"));
  });

  it("opened with only new jobs, searches after the visit has moved, never before", async () => {
    let answer = () => {};
    const answered = new Promise<void>((resolve) => (answer = resolve));
    let visitAsked = false;
    server.use(
      http.post("/api/v1/jobs/visit", async () => {
        visitAsked = true;
        await answered;
        return HttpResponse.json({ since: "2026-12-08T09:05:00Z", count: 1 });
      }),
    );
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs?since=last_visit");

    await waitFor(() => expect(visitAsked).toBe(true));
    expect(asked).toHaveLength(0);
    answer();
    await screen.findByText("About 3 jobs");
    expect(asked.map(String)).toEqual(["since=last_visit&limit=25"]);
  });

  it("shows no New marks and no filter on a first visit", async () => {
    lastVisit(null, 0);
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");

    expect(screen.queryByText("New")).toBeNull();
    expect(screen.queryByRole("button", { name: /New since your last visit/ })).toBeNull();
  });

  it("f3_on_a_phone_only_search_the_quick_filters_and_filters_sit_above_the_list", async () => {
    const real = window.matchMedia;
    window.matchMedia = (query: string) =>
      Object.defineProperty(real.call(window, query), "matches", { value: false });
    try {
      searchReturns(searchPage(JOBS));
      openJobs("/jobs");
      await waitFor(() => expect(rows()).toHaveLength(3));
      const more = screen.getByText("More").closest("details");
      expect(more?.open).toBe(false);
      for (const link of ["Passed jobs", "Paste a job post", "Edit watchlist"]) {
        expect(more?.contains(screen.getByText(link))).toBe(true);
      }
      expect(more?.contains(screen.getByRole("group", { name: "Quick filters" }))).toBe(false);
      expect(more?.contains(screen.getByRole("link", { name: "Saved searches" }))).toBe(true);
      // Height for the list: "More" shares the count's line; the title is hidden but still read out.
      expect(screen.getByText(/^About \d+ jobs$/).parentElement?.contains(more!)).toBe(true);
      expect(
        screen.getByRole("heading", { level: 1, name: "Jobs" }).closest(".max-lg\\:sr-only"),
      ).toBeTruthy();
    } finally {
      window.matchMedia = real;
    }
  });

  it("f3_saved_searches_sits_under_the_header_on_a_wide_screen", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(screen.getByRole("link", { name: "Saved searches" }).closest("details")).toBeNull();
  });

  it("f3_pick_one_chips_have_no_remove_mark", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await waitFor(() => expect(rows()).toHaveLength(3));
    // List is chosen, not a filter to remove, so it has no ×.
    expect(screen.getByRole("button", { name: "List" }).textContent).toBe("List");
    fireEvent.click(screen.getByRole("button", { name: /^Filters/ }));
    expect(screen.getByRole("button", { name: "Newest first" }).textContent).toBe("Newest first");
  });

  it("v3_table_view_shows_the_deal_table_and_keeps_it_in_the_address", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await waitFor(() => expect(rows()).toHaveLength(3));
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(address()).toBe("/jobs?view=table");
    const table = await screen.findByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(4); // header + 3 jobs
    expect(within(table).getByRole("checkbox", { name: `Select ${acme.title}` })).toBeTruthy();
  });

  it("v3_a_table_row_opens_the_job_beside_a_narrow_list_and_esc_closes_it", async () => {
    searchReturns(searchPage(JOBS));
    showJob(acme);
    openJobs("/jobs?view=table");
    const table = await screen.findByRole("table");
    fireEvent.click(within(table).getByRole("button", { name: `Open ${acme.title}` }));
    const pane = await screen.findByRole("region", { name: "Job details" });
    expect(await within(pane).findByRole("heading", { name: acme.title })).toBeTruthy();
    fireEvent.keyDown(document.body, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("region", { name: "Job details" })).toBeNull());
  });

  it("v3_compact_density_is_kept_in_the_address_and_tightens_the_table", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs?view=table");
    const table = await screen.findByRole("table");
    expect(within(table).getByText("Example Bank")).toBeTruthy(); // roomy: the end client line
    fireEvent.click(screen.getByRole("button", { name: "Compact" }));
    expect(address()).toBe("/jobs?view=table&density=compact");
    await waitFor(() => expect(within(table).queryByText("Example Bank")).toBeNull());
    expect(screen.getByRole("button", { name: "Compact" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
  });

  it("v3_v_switches_between_cards_and_table_but_not_while_typing", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await waitFor(() => expect(rows()).toHaveLength(3));
    fireEvent.keyDown(screen.getByRole("searchbox"), { key: "v" });
    expect(address()).toBe("/jobs");
    fireEvent.keyDown(document.body, { key: "v" });
    expect(address()).toBe("/jobs?view=table");
    fireEvent.keyDown(document.body, { key: "v" });
    expect(address()).toBe("/jobs?view=cards");
  });

  it("says set your preferences once above the cards or the list, not on each job", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs?view=cards");
    expect(await screen.findAllByRole("article")).toHaveLength(3);
    const hint = { name: "Set your preferences to see how well jobs fit" };
    expect(screen.getAllByRole("link", hint)).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "List" }));
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(screen.getAllByRole("link", hint)).toHaveLength(1);
    expect(screen.queryByText("Set preferences to see your match")).toBeNull();
  });

  it("folds search tips and hidden words into Search options; Save this search sits with the views", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await waitFor(() => expect(rows()).toHaveLength(3));
    const options = screen.getByText("Search options").closest("details")!;
    expect(within(options).getByText("Search tips")).toBeTruthy();
    expect(within(options).getByText(/Hidden from your search/)).toBeTruthy();
    const views = screen.getByRole("group", { name: "View" });
    expect(
      views.parentElement!.contains(screen.getByRole("button", { name: "Save this search" })),
    ).toBe(true);
  });

  it("another view closes the open job, so a quick Esc then Cards never brings it back", async () => {
    searchReturns(searchPage(JOBS));
    showJob(acme);
    openJobs(`/jobs?open=${acme.id}`);
    await screen.findByRole("region", { name: "Job details" });
    fireEvent.click(screen.getByRole("button", { name: "Cards" }));
    expect(address()).toBe("/jobs?view=cards");
    expect(await screen.findAllByRole("article")).toHaveLength(3);
  });

  it("v3_a_phone_shows_cards_even_when_the_table_was_chosen", async () => {
    const real = window.matchMedia;
    window.matchMedia = (query: string) =>
      Object.defineProperty(real.call(window, query), "matches", { value: false });
    try {
      searchReturns(searchPage(JOBS));
      openJobs("/jobs?view=table");
      // A wide table does not fit a phone (design v3): the same jobs as cards.
      expect(await screen.findAllByRole("article")).toHaveLength(3);
      expect(screen.queryByRole("table")).toBeNull();
    } finally {
      window.matchMedia = real;
    }
  });
});
