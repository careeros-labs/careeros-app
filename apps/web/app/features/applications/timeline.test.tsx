import { fireEvent, screen, waitFor, within } from "@testing-library/react";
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
  it("marks rows brought in by an import, and only those", async () => {
    const fake = api();
    fake.add(
      application.id,
      makeEvent({
        id: "i1",
        type: "stage_changed",
        at: "2026-12-01T09:00:00Z",
        from_stage: "saved",
        to_stage: "applied",
        imported: true,
      }),
    );
    fake.add(
      application.id,
      makeEvent({ id: "i2", type: "note", at: "2026-12-02T09:00:00Z", note: "Called them." }),
    );
    const panel = await openTimeline();
    const [newest, older] = await within(panel).findAllByRole("listitem");
    if (!newest || !older) throw new Error("two timeline rows expected");
    expect(within(older).getByText("Imported")).toBeTruthy();
    expect(within(newest).queryByText("Imported")).toBeNull();
  });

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

  it("says why CareerOS moved a stage on its own", async () => {
    const fake = api();
    const reason = "Moved by mail from no-reply@hire.lever.co on 8 Dec 2026: rejection";
    fake.add(
      application.id,
      makeEvent({
        type: "stage_changed",
        actor: "system",
        from_stage: "applied",
        to_stage: "rejected",
        reason,
      }),
    );
    const panel = await openTimeline();

    expect(await within(panel).findByText(reason)).toBeTruthy();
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

  it("adds a note once, even after a double click, and clears the box", async () => {
    const fake = api();
    const panel = await openTimeline();
    const form = within(panel).getByRole("form", { name: "Add to the timeline" });
    fireEvent.change(within(form).getByLabelText("Note"), { target: { value: "Called Sam." } });
    const add = within(form).getByRole("button", { name: "Add" });
    fireEvent.click(add);
    fireEvent.click(add);

    expect(await within(panel).findByText("Called Sam.")).toBeTruthy();
    expect(fake.events.get(application.id)).toHaveLength(1);
    // Every request of one click carries the same key, so the server keeps one row.
    expect(new Set(fake.posted.map((p) => p.key)).size).toBe(1);
    expect(fake.posted[0]?.key).toMatch(/^[0-9a-f-]{36}$/);
    expect(fake.posted[0]?.body).toEqual({ type: "note", note: "Called Sam." });
    await waitFor(() =>
      expect(within(form).getByLabelText<HTMLTextAreaElement>("Note").value).toBe(""),
    );

    // The next click is a new row with a new key.
    fireEvent.change(within(form).getByLabelText("What happened"), {
      target: { value: "follow_up_sent" },
    });
    fireEvent.click(add);
    expect(await within(panel).findByText("You sent a follow-up")).toBeTruthy();
    expect(new Set(fake.posted.map((p) => p.key)).size).toBe(2);
  });

  it("asks for the missing note or day and sends nothing", async () => {
    const fake = api();
    const panel = await openTimeline();
    const form = within(panel).getByRole("form", { name: "Add to the timeline" });
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    expect(within(form).getByText("Write the note first.")).toBeTruthy();

    fireEvent.change(within(form).getByLabelText("What happened"), {
      target: { value: "follow_up_snoozed" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    expect(within(form).getByText("Pick the day to be reminded.")).toBeTruthy();
    expect(fake.posted).toHaveLength(0);

    fireEvent.change(within(form).getByLabelText("Remind me on"), {
      target: { value: "2026-12-30" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    await waitFor(() => expect(fake.posted).toHaveLength(1));
    expect(fake.posted[0]?.body).toEqual({ type: "follow_up_snoozed", remind_on: "2026-12-30" });
  });

  it("says so when the row could not be added", async () => {
    api();
    server.use(http.post("/api/v1/applications/:id/events", failure));
    const panel = await openTimeline();
    const form = within(panel).getByRole("form", { name: "Add to the timeline" });
    fireEvent.change(within(form).getByLabelText("Note"), { target: { value: "Hi" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    expect(await within(form).findByText("Could not add it. Try again.")).toBeTruthy();
  });
});
