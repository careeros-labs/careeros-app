import type { SavedSearchIn, WatchIn, WatchListOut, WatchOut } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, delay, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOBS, searchPage } from "../../mocks/jobs";
import { makeSavedSearch } from "../../mocks/saved-searches";
import { renderScreens } from "../../mocks/test-server";
import { watchesApi } from "../../mocks/watches";
import { openJobs, searchReturns, server } from "./test-setup";
import { Watchlist } from "./watchlist";

const error = (status: number, code = "x") =>
  HttpResponse.json({ error: { code, message: "" } }, { status });

function api({ full = false, failRemove = false } = {}) {
  const watches = watchesApi();
  const sent: WatchIn[] = [];
  server.use(
    http.get("/api/v1/watches", () => HttpResponse.json<WatchListOut>(watches.list())),
    http.post("/api/v1/watches", async ({ request }) => {
      const body = (await request.json()) as WatchIn;
      sent.push(body);
      if (full) return error(422, "validation_failed");
      const [added, created] = watches.add(body);
      return HttpResponse.json<WatchOut>(added, { status: created ? 201 : 200 });
    }),
    http.delete("/api/v1/watches/:id", ({ params }) =>
      failRemove || !watches.remove(String(params.id))
        ? error(500)
        : new HttpResponse(null, { status: 204 }),
    ),
  );
  return sent;
}

function open() {
  return renderScreens({ "/": Watchlist }, "/");
}

async function watch(kind: "Company" | "Skill", value: string) {
  fireEvent.change(screen.getByLabelText("Kind"), { target: { value: kind.toLowerCase() } });
  fireEvent.change(screen.getByLabelText("Company or skill"), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "Watch" }));
  await screen.findByText(new RegExp(`^Watching ${value.trim()}\\.$`, "i"));
}

describe("Watchlist", () => {
  it("says it is loading, then that you watch nothing yet", async () => {
    server.use(
      http.get("/api/v1/watches", async () => {
        await delay(50);
        return HttpResponse.json({ items: [] });
      }),
    );
    open();
    expect(screen.getByText("Loading your watchlist…")).toBeTruthy();
    expect(await screen.findByText("You watch nothing yet.")).toBeTruthy();
  });

  it("explains a load error and tries again", async () => {
    server.use(http.get("/api/v1/watches", () => error(500)));
    open();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Your watchlist could not be loaded.");
    api();
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("You watch nothing yet.")).toBeTruthy();
  });

  it("watches a company and a skill, and the same name twice stays one", async () => {
    const sent = api();
    open();
    await screen.findByText("You watch nothing yet.");
    await watch("Company", "Example Bank");
    await watch("Skill", "Kafka");
    await watch("Company", "example bank");
    const list = await screen.findByRole("list", { name: "Watching" });
    expect(
      within(list)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(["Example Bank CompanyRemove", "Kafka SkillRemove"]);
    expect(sent).toEqual([
      { kind: "company", value: "Example Bank" },
      { kind: "skill", value: "Kafka" },
      { kind: "company", value: "example bank" },
    ]);
  });

  it("asks for a name before watching", async () => {
    const sent = api();
    open();
    await screen.findByText("You watch nothing yet.");
    fireEvent.click(screen.getByRole("button", { name: "Watch" }));
    expect(await screen.findByText("Type a company or skill first.")).toBeTruthy();
    expect(sent).toEqual([]);
  });

  it("says when the watchlist is full", async () => {
    api({ full: true });
    open();
    await screen.findByText("You watch nothing yet.");
    fireEvent.change(screen.getByLabelText("Company or skill"), { target: { value: "Airflow" } });
    fireEvent.click(screen.getByRole("button", { name: "Watch" }));
    expect(await screen.findByText("You watch 50 names. Remove one first.")).toBeTruthy();
  });

  it("stops watching a name, and says when that fails", async () => {
    api();
    open();
    await screen.findByText("You watch nothing yet.");
    await watch("Skill", "Kafka");
    fireEvent.click(await screen.findByRole("button", { name: "Remove Kafka" }));
    expect(await screen.findByText("Stopped watching Kafka.")).toBeTruthy();
    expect(await screen.findByText("You watch nothing yet.")).toBeTruthy();

    api({ failRemove: true });
    await watch("Skill", "Airflow");
    fireEvent.click(await screen.findByRole("button", { name: "Remove Airflow" }));
    expect(await screen.findByText("Could not remove. Try again.")).toBeTruthy();
  });
});

describe("Watching on Jobs", () => {
  it("marks watched jobs and filters to them with Only watched", async () => {
    const [acme, ...rest] = JOBS;
    const asked = searchReturns(searchPage([{ ...acme!, watching: ["Acme Analytics"] }, ...rest]));
    openJobs("/jobs");
    const chip = await screen.findByText(/^Watching:/);
    expect(chip.textContent).toBe("Watching: Acme Analytics");
    expect(screen.getAllByText(/^Watching:/)).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Filters" }));
    fireEvent.click(screen.getByRole("button", { name: "Only watched" }));
    await screen.findByText("watched=true", { exact: false, selector: "output" });
    expect(asked.at(-1)?.get("watched")).toBe("true");
    expect(screen.getByRole("link", { name: "Edit watchlist" }).getAttribute("href")).toBe(
      "/saved-searches#watchlist",
    );
  });

  it("keeps Only watched out of a saved search, which cannot store it yet", async () => {
    searchReturns(searchPage([]));
    const posted: SavedSearchIn[] = [];
    server.use(
      http.post("/api/v1/saved-searches", async ({ request }) => {
        posted.push((await request.json()) as SavedSearchIn);
        return HttpResponse.json(makeSavedSearch({ id: "new" }), { status: 201 });
      }),
    );
    openJobs("/jobs?q=python&watched=true");
    fireEvent.click(await screen.findByRole("button", { name: "Save this search" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(posted[0]?.filters).toEqual({ q: "python" });
  });
});
