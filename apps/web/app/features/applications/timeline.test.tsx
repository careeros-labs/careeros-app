import type { TimelineEventOut } from "@careeros/api-client";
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
  renderScreens({ "/applications": ApplicationsPage }, "/applications?view=table");
  fireEvent.click(await screen.findByRole("link", { name: "Open Senior Data Engineer" }));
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

  describe("Undo of a move made by mail", () => {
    const daysAgo = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();
    const mailMove = (overrides: Partial<TimelineEventOut>) =>
      makeEvent({
        type: "stage_changed",
        actor: "system",
        from_stage: "applied",
        to_stage: "rejected",
        reason: "Moved by mail from no-reply@hire.lever.co on 8 Dec 2026: rejection",
        ...overrides,
      });
    const UNDO = "Undo the move made by mail";
    const undoButtons = (row: HTMLElement) => within(row).queryAllByRole("button", { name: UNDO });

    it("shows Undo on the newest move made by mail", async () => {
      api().add(application.id, mailMove({ id: "m1", at: daysAgo(2) }));
      const panel = await openTimeline();
      const [row] = await within(panel).findAllByRole("listitem");
      expect(undoButtons(row!)).toHaveLength(1);
    });

    it("shows no Undo on an older move by mail when the person moved it since", async () => {
      const fake = api();
      fake.add(application.id, mailMove({ id: "old", at: daysAgo(3) }));
      fake.add(
        application.id,
        makeEvent({
          id: "mine",
          type: "stage_changed",
          at: daysAgo(1),
          from_stage: "rejected",
          to_stage: "interview",
        }),
      );
      const panel = await openTimeline();
      await within(panel).findAllByRole("listitem");
      expect(within(panel).queryByRole("button", { name: UNDO })).toBeNull();
    });

    it("shows no Undo on a move made by mail over 30 days ago", async () => {
      api().add(application.id, mailMove({ id: "stale", at: daysAgo(31) }));
      const panel = await openTimeline();
      await within(panel).findAllByRole("listitem");
      expect(within(panel).queryByRole("button", { name: UNDO })).toBeNull();
    });

    it("sends the application's version and loads the timeline and the list again", async () => {
      const fake = api();
      fake.add(application.id, mailMove({ id: "m1", at: daysAgo(2) }));
      let listLoads = 0;
      const undone: { url: string; ifMatch: string | null }[] = [];
      server.use(
        http.get("/api/v1/applications", () => {
          listLoads += 1;
          return HttpResponse.json(applicationPage([application]));
        }),
        http.post("/api/v1/mail/moves/:id/undo", ({ request }) => {
          undone.push({ url: request.url, ifMatch: request.headers.get("If-Match") });
          fake.add(
            application.id,
            makeEvent({
              id: "back",
              type: "stage_changed",
              at: daysAgo(0),
              from_stage: "rejected",
              to_stage: "applied",
            }),
          );
          return HttpResponse.json({});
        }),
      );
      const panel = await openTimeline();
      const loadsBefore = listLoads;
      fireEvent.click(await within(panel).findByRole("button", { name: UNDO }));

      expect(await within(panel).findByText("Moved from Not selected to Applied")).toBeTruthy();
      expect(undone[0]!.url).toMatch(/\/api\/v1\/mail\/moves\/m1\/undo$/);
      expect(undone[0]!.ifMatch).toBe(`"${application.version}"`);
      expect(listLoads).toBeGreaterThan(loadsBefore);
      expect(within(panel).queryByRole("button", { name: UNDO })).toBeNull();
    });

    it("says in plain words when the move can no longer be undone, and loads again", async () => {
      const fake = api();
      fake.add(application.id, mailMove({ id: "m1", at: daysAgo(2) }));
      server.use(
        http.post("/api/v1/mail/moves/:id/undo", () => {
          // Meanwhile the person moved it on another device.
          fake.add(
            application.id,
            makeEvent({
              id: "elsewhere",
              type: "stage_changed",
              at: daysAgo(0),
              from_stage: "rejected",
              to_stage: "interview",
            }),
          );
          return HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
        }),
      );
      const panel = await openTimeline();
      fireEvent.click(await within(panel).findByRole("button", { name: UNDO }));

      expect(await within(panel).findByText("Moved from Not selected to Interview")).toBeTruthy();
      expect(within(panel).queryByRole("button", { name: UNDO })).toBeNull();
      expect(within(panel).getByText("This move can no longer be undone.")).toBeTruthy();
    });
  });

  it("says when there is nothing yet, and when it cannot load, with Try again", async () => {
    api();
    let panel = await openTimeline();
    expect(await within(panel).findByText(/Nothing here yet/)).toBeTruthy();

    server.use(http.get("/api/v1/applications/:id/timeline", failure));
    // Another tab and back mounts the timeline again, so it asks once more.
    fireEvent.click(screen.getByRole("tab", { name: "Job" }));
    fireEvent.click(screen.getByRole("tab", { name: "Timeline" }));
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

  it("shows the posting changes card only once the person has applied", async () => {
    api();
    const saved = await openTimeline();
    expect(
      within(saved).queryByRole("region", { name: "The posting since you applied" }),
    ).toBeNull();
  });

  it("loads the posting changes card with the timeline of an applied application", async () => {
    const applied = { ...application, applied_at: "2026-12-03T15:00:00Z" };
    server.use(
      http.get("/api/v1/applications", () => HttpResponse.json(applicationPage([applied]))),
    );
    server.use(...timelineApi().handlers);
    const panel = await openTimeline();
    const card = await within(panel).findByRole("region", {
      name: "The posting since you applied",
    });
    expect(
      await within(card).findByText("No copy from when you applied, so nothing to compare."),
    ).toBeTruthy();
  });
});
