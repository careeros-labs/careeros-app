import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { applicationPage, makeApplication } from "../../mocks/applications";
import { renderScreens, server } from "../../mocks/test-server";
import { makeEvent, timelineApi } from "../../mocks/timeline";
import { ApplicationsPage } from "./applications-page";

const application = makeApplication({ stage: "applied" });
const failure = () =>
  HttpResponse.json({ error: { code: "internal_error", message: "" } }, { status: 500 });

function api() {
  server.use(
    http.get("/api/v1/applications", () => HttpResponse.json(applicationPage([application]))),
  );
  const fake = timelineApi();
  server.use(...fake.handlers);
  return fake;
}

async function openTimeline() {
  renderScreens({ "/applications": ApplicationsPage }, "/applications");
  fireEvent.click(await screen.findByRole("button", { name: "Timeline for Senior Data Engineer" }));
  return screen.findByRole("region", { name: "Timeline for Senior Data Engineer" });
}

describe("Timeline of an application", () => {
  it("lists what happened newest first, in plain words, with the notes", async () => {
    const fake = api();
    fake.add(
      application.id,
      makeEvent({
        id: "e1",
        type: "stage_changed",
        at: "2026-12-01T09:00:00Z",
        from_stage: "saved",
        to_stage: "applied",
      }),
    );
    fake.add(
      application.id,
      makeEvent({ id: "e2", type: "round_added", at: "2026-12-02T09:00:00Z" }),
    );
    fake.add(
      application.id,
      makeEvent({ id: "e3", type: "note", at: "2026-12-03T09:00:00Z", note: "Lina said Friday." }),
    );
    fake.add(
      application.id,
      makeEvent({
        id: "e4",
        type: "follow_up_snoozed",
        at: "2026-12-04T09:00:00Z",
        remind_on: "2026-12-20",
      }),
    );
    fake.add(
      application.id,
      makeEvent({ id: "e5", type: "reply_received", at: "2026-12-05T09:00:00Z" }),
    );
    fake.add(
      application.id,
      makeEvent({ id: "e6", type: "follow_up_sent", at: "2026-12-06T09:00:00Z" }),
    );
    const panel = await openTimeline();

    const list = await within(panel).findByRole("list", { name: "What happened" });
    const rows = within(list)
      .getAllByRole("listitem")
      .map((row) => row.querySelector("strong")?.textContent);
    expect(rows).toEqual([
      "You sent a follow-up",
      "They replied",
      "Follow-up snoozed until Dec 20, 2026",
      "Note",
      "Interview round added",
      "Moved from Saved to Applied",
    ]);
    expect(within(list).getByText("Lina said Friday.")).toBeTruthy();
  });

  it("says when there is nothing yet, and when it cannot load, with Try again", async () => {
    api();
    let panel = await openTimeline();
    expect(await within(panel).findByText(/Nothing here yet/)).toBeTruthy();

    server.use(http.get("/api/v1/applications/:id/timeline", failure));
    fireEvent.click(screen.getByRole("button", { name: "Timeline for Senior Data Engineer" }));
    fireEvent.click(screen.getByRole("button", { name: "Timeline for Senior Data Engineer" }));
    panel = await screen.findByRole("region", { name: "Timeline for Senior Data Engineer" });
    expect(await within(panel).findByText("The timeline could not be loaded.")).toBeTruthy();
    expect(within(panel).getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
