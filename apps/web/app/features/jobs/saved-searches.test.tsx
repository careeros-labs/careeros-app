import type { SavedSearchIn, SavedSearchOut, SavedSearchPatch } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { searchPage } from "../../mocks/jobs";
import { makeSavedSearch } from "../../mocks/saved-searches";
import { renderScreens } from "../../mocks/test-server";
import { SavedSearchesPage } from "./saved-searches-page";
import { JobsPage } from "./jobs-page";
import { searchReturns, server } from "./test-setup";

const remotePython = makeSavedSearch();
const weeklyJava = makeSavedSearch({
  id: "0193b0a0-0000-7000-8000-0000000005a2",
  name: "Java in Austin",
  filters: { q: "java", location: "Austin, TX", posted_within: 7 },
  notify: false,
  frequency: "weekly",
});

function listReturns(searches: SavedSearchOut[]) {
  server.use(http.get("/api/v1/saved-searches", () => HttpResponse.json(searches)));
}

function openSavedSearches() {
  return renderScreens(
    { "/saved-searches": SavedSearchesPage, "/jobs": JobsPage },
    "/saved-searches",
  );
}

function row(name: string) {
  return screen.getByRole("listitem", { name });
}

describe("Save this search", () => {
  it("srch01_says_when_a_filter_is_not_saved_yet", async () => {
    searchReturns(searchPage([]));
    renderScreens({ "/jobs": JobsPage }, "/jobs?q=python&max_years=3&city=Austin");
    await screen.findByRole("button", { name: "Save this search" });
    expect(screen.getByText("These filters are not saved yet: years, city.")).toBeTruthy();
  });

  it("saves the URL filters with a readable name and the chosen alert", async () => {
    searchReturns(searchPage([]));
    listReturns([]);
    const posted: SavedSearchIn[] = [];
    server.use(
      http.post("/api/v1/saved-searches", async ({ request }) => {
        const body = (await request.json()) as SavedSearchIn;
        posted.push(body);
        return HttpResponse.json(makeSavedSearch({ ...body, id: "new" }), { status: 201 });
      }),
    );
    renderScreens({ "/jobs": JobsPage }, "/jobs?q=python&tax_terms=c2c&workplace=remote");

    fireEvent.click(await screen.findByRole("button", { name: "Save this search" }));
    const name = screen.getByRole("textbox", { name: "Name" });
    expect((name as HTMLInputElement).value).toBe("python · C2C · Remote");
    fireEvent.click(screen.getByRole("checkbox", { name: "Email me new jobs that match" }));
    fireEvent.change(screen.getByRole("combobox", { name: "How often" }), {
      target: { value: "weekly" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(posted).toEqual([
      {
        name: "python · C2C · Remote",
        filters: { q: "python", tax_terms: ["c2c"], workplace: ["remote"] },
        notify: true,
        frequency: "weekly",
      },
    ]);
    expect(screen.getByRole("link", { name: "See your saved searches" }).getAttribute("href")).toBe(
      "/saved-searches",
    );
  });

  it("says plainly when the 20-alert limit is reached", async () => {
    searchReturns(searchPage([]));
    server.use(
      http.post("/api/v1/saved-searches", () =>
        HttpResponse.json(
          { error: { code: "alert_cap_reached", message: "Too many alerts." } },
          { status: 409 },
        ),
      ),
    );
    renderScreens({ "/jobs": JobsPage }, "/jobs?q=python");

    fireEvent.click(await screen.findByRole("button", { name: "Save this search" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Email me new jobs that match" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "You have 20 email alerts. Turn one off in Saved searches first, or save without email.",
    );
  });
  it("starts a long search's name within 100 characters and never sends more", async () => {
    searchReturns(searchPage([]));
    const posted: SavedSearchIn[] = [];
    server.use(
      http.post("/api/v1/saved-searches", async ({ request }) => {
        const body = (await request.json()) as SavedSearchIn;
        posted.push(body);
        return HttpResponse.json(makeSavedSearch({ ...body, id: "new" }), { status: 201 });
      }),
    );
    const q = "senior data engineer python spark airflow ".repeat(4).trim();
    renderScreens({ "/jobs": JobsPage }, `/jobs?q=${encodeURIComponent(q)}`);

    fireEvent.click(await screen.findByRole("button", { name: "Save this search" }));
    const name = screen.getByRole<HTMLInputElement>("textbox", { name: "Name" });
    expect(name.value.length).toBeLessThanOrEqual(100);
    expect(name.value.endsWith("…")).toBe(true);
    expect(name.maxLength).toBe(100);
    fireEvent.change(name, { target: { value: "   " } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(posted[0]!.name.length).toBeLessThanOrEqual(100);
  });
});

describe("Saved searches screen", () => {
  it("lists each search with its filters, its alert, and Open goes to Jobs with those filters", async () => {
    listReturns([remotePython, weeklyJava]);
    searchReturns(searchPage([]));
    openSavedSearches();

    await screen.findByRole("listitem", { name: "Remote Python C2C" });
    expect(row("Remote Python C2C").textContent).toContain("python · C2C · Remote");
    const alert = within(row("Remote Python C2C")).getByRole("switch", { name: /Email alerts/ });
    expect(alert.getAttribute("aria-checked")).toBe("true");
    expect(row("Remote Python C2C").textContent).toContain("Daily");
    expect(row("Java in Austin").textContent).toContain("java · Austin, TX · Last 7 days");
    expect(
      within(row("Java in Austin"))
        .getByRole("switch", { name: /Email alerts/ })
        .getAttribute("aria-checked"),
    ).toBe("false");

    fireEvent.click(within(row("Java in Austin")).getByRole("link", { name: /Open/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Jobs" })).toBeTruthy();
    expect(screen.getByRole("status", { name: "Address" }).textContent).toBe(
      "/jobs?q=java&location=Austin%2C+TX&posted_within=7",
    );
  });

  it("turns the alert off, renames, and deletes only after a confirm", async () => {
    let searches = [remotePython];
    const patches: SavedSearchPatch[] = [];
    let deleted = 0;
    server.use(
      http.get("/api/v1/saved-searches", () => HttpResponse.json(searches)),
      http.patch("/api/v1/saved-searches/:id", async ({ request }) => {
        const patch = (await request.json()) as SavedSearchPatch;
        patches.push(patch);
        searches = [{ ...searches[0]!, ...(patch as Partial<SavedSearchOut>) }];
        return HttpResponse.json(searches[0]);
      }),
      http.delete("/api/v1/saved-searches/:id", () => {
        deleted += 1;
        searches = [];
        return new HttpResponse(null, { status: 204 });
      }),
    );
    openSavedSearches();

    const alert = await screen.findByRole("switch", { name: /Email alerts/ });
    fireEvent.click(alert);
    await waitFor(() => expect(alert.getAttribute("aria-checked")).toBe("false"));
    expect(patches).toEqual([{ notify: false }]);

    fireEvent.click(screen.getByRole("button", { name: /Rename/ }));
    fireEvent.change(screen.getByRole("textbox", { name: "New name" }), {
      target: { value: "Python, remote" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save name" }));
    expect(await screen.findByRole("listitem", { name: "Python, remote" })).toBeTruthy();
    expect(patches[1]).toEqual({ name: "Python, remote" });

    fireEvent.click(screen.getByRole("button", { name: /Delete/ }));
    expect(deleted).toBe(0);
    fireEvent.click(screen.getByRole("button", { name: "Keep it" }));
    fireEvent.click(screen.getByRole("button", { name: /Delete/ }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, delete" }));
    expect(await screen.findByText(/Save a search on the Jobs page/)).toBeTruthy();
    expect(deleted).toBe(1);
  });

  it("shows the next step when there are no saved searches", async () => {
    listReturns([]);
    openSavedSearches();

    expect(
      await screen.findByText("Save a search on the Jobs page to get new matches by email."),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Go to Jobs" }).getAttribute("href")).toBe("/jobs");
  });

  it("says the list could not load and tries again", async () => {
    let calls = 0;
    server.use(
      http.get("/api/v1/saved-searches", () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 })
          : HttpResponse.json([remotePython]);
      }),
    );
    openSavedSearches();

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Your saved searches could not be loaded.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("listitem", { name: "Remote Python C2C" })).toBeTruthy();
  });
  it("says a search was already removed when the API answers 404, and refreshes the list", async () => {
    let searches = [remotePython];
    server.use(
      http.get("/api/v1/saved-searches", () => HttpResponse.json(searches)),
      http.patch("/api/v1/saved-searches/:id", () => {
        searches = [];
        return HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
      }),
    );
    openSavedSearches();

    fireEvent.click(await screen.findByRole("switch", { name: /Email alerts/ }));

    expect(await screen.findByText("This saved search was already removed.")).toBeTruthy();
    expect(await screen.findByText(/Save a search on the Jobs page/)).toBeTruthy();
  });

  it("refuses a blank new name with a message and sends nothing", async () => {
    listReturns([remotePython]);
    const patches: unknown[] = [];
    server.use(
      http.patch("/api/v1/saved-searches/:id", () => {
        patches.push(1);
        return HttpResponse.json(remotePython);
      }),
    );
    openSavedSearches();

    fireEvent.click(await screen.findByRole("button", { name: /Rename/ }));
    fireEvent.change(screen.getByRole("textbox", { name: "New name" }), {
      target: { value: "   " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save name" }));

    expect(screen.getByRole("alert").textContent).toBe("Type a name for this search.");
    expect(patches).toEqual([]);
  });

  it("moves focus to Keep it when the delete question opens; Escape closes it and returns focus", async () => {
    listReturns([remotePython]);
    openSavedSearches();

    const remove = await screen.findByRole("button", { name: /Delete/ });
    fireEvent.click(remove);
    const keep = screen.getByRole("button", { name: "Keep it" });
    expect(document.activeElement).toBe(keep);

    fireEvent.keyDown(keep, { key: "Escape" });
    expect(screen.queryByRole("button", { name: "Yes, delete" })).toBeNull();
    expect(document.activeElement).toBe(remove);

    fireEvent.click(remove);
    fireEvent.click(screen.getByRole("button", { name: "Keep it" }));
    expect(document.activeElement).toBe(remove);
  });
});
