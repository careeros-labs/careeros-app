import type { SavedSearchOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { makeSavedSearch } from "../../mocks/saved-searches";
import { renderScreens, server } from "../../mocks/test-server";
import { GoQuiet, type QuietState } from "./go-quiet";

const loud = makeSavedSearch({ id: "s1", name: "Data jobs", notify: true, fast_lane: true });
const daily = makeSavedSearch({ id: "s2", name: "Remote Java", notify: true, fast_lane: false });
const quiet = makeSavedSearch({ id: "s3", name: "Old search", notify: false, fast_lane: false });

function fake(start: SavedSearchOut[]) {
  let searches = [...start];
  const sent: { id: string; body: unknown }[] = [];
  server.use(
    http.get("/api/v1/saved-searches", () => HttpResponse.json(searches)),
    http.patch("/api/v1/saved-searches/:id", async ({ request, params }) => {
      const body = (await request.json()) as Partial<SavedSearchOut>;
      sent.push({ id: String(params.id), body });
      searches = searches.map((s) => (s.id === params.id ? { ...s, ...body } : s));
      return HttpResponse.json(searches.find((s) => s.id === params.id));
    }),
  );
  return sent;
}

function Holder() {
  const [state, setState] = useState<QuietState | null>(null);
  return <GoQuiet state={state} onChange={setState} />;
}

function open() {
  return renderScreens({ "/": Holder }, "/");
}

describe("Go quiet after a job", () => {
  it("turns off the alerts that are on, only after the click, and turning them back on restores exactly those", async () => {
    const sent = fake([loud, daily, quiet]);
    open();
    const button = await screen.findByRole("button", { name: "Go quiet" });
    expect(screen.getByText(/Email alerts for your 2 saved searches turn off/)).toBeTruthy();
    expect(sent).toEqual([]);

    fireEvent.click(button);
    await waitFor(() =>
      expect(sent).toEqual(
        expect.arrayContaining([
          { id: "s1", body: { notify: false } },
          { id: "s2", body: { notify: false } },
        ]),
      ),
    );
    expect(sent).toHaveLength(2);
    expect(await screen.findByText(/Alerts are off for 2 saved searches/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Turn alerts back on" }));
    await waitFor(() => expect(sent).toHaveLength(4));
    expect(sent.slice(2)).toEqual(
      expect.arrayContaining([
        { id: "s1", body: { notify: true, fast_lane: true } },
        { id: "s2", body: { notify: true } },
      ]),
    );
  });

  it("says nothing when no saved search sends alerts", async () => {
    fake([quiet]);
    open();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Go quiet" })).toBeNull());
  });

  it("keeps the way back for the searches that changed when another one fails", async () => {
    const sent = fake([loud, daily]);
    server.use(
      http.patch("/api/v1/saved-searches/s2", () =>
        HttpResponse.json({ error: { code: "internal_error", message: "" } }, { status: 500 }),
      ),
    );
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Go quiet" }));
    expect(await screen.findByText(/Alerts are off for 1 saved search\./)).toBeTruthy();
    expect(screen.getByText(/Alerts stayed on for 1 saved search\. Turn them off in/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Saved searches" }).getAttribute("href")).toBe(
      "/saved-searches",
    );
    fireEvent.click(screen.getByRole("button", { name: "Turn alerts back on" }));
    await waitFor(() =>
      expect(sent).toEqual([
        { id: "s1", body: { notify: false } },
        { id: "s1", body: { notify: true, fast_lane: true } },
      ]),
    );
  });
});
