import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeApplication } from "../../mocks/applications";
import { callsApi, makeCall } from "../../mocks/calls";
import { makePerson, peopleApi } from "../../mocks/contacts";
import { renderScreens, server } from "../../mocks/test-server";
import { ContactPage } from "./contact-page";

const application = makeApplication({ stage: "screening" });
const person = makePerson({
  applications: [{ application_id: application.id, job: application.job }],
});
const screens = { "/network/contacts/:contactId": ContactPage };
const path = `/network/contacts/${person.id}`;

/** Priya with one linked application, and an in-memory calls API holding `calls`. */
function api(...calls: ReturnType<typeof makeCall>[]) {
  const people = peopleApi(() => application.job);
  people.people.push(person);
  const fake = callsApi(
    (id) => (id === application.id ? application : undefined),
    () => [application.id],
  );
  fake.calls.push(...calls);
  server.use(
    ...people.handlers,
    ...fake.handlers,
    http.get("/api/v1/applications", () => HttpResponse.json({ items: [], next_cursor: null })),
  );
  return fake;
}

function fill(scope: HTMLElement, label: string, value: string) {
  fireEvent.change(within(scope).getByLabelText(label), { target: { value } });
}

async function briefing() {
  return screen.findByRole("region", { name: "Before you call Priya Raman" });
}

describe("Call desk on the contact page", () => {
  it("shows an empty briefing and no calls before the first call", async () => {
    api();
    renderScreens(screens, path);
    const brief = await briefing();
    expect(await within(brief).findByText("Nothing told yet.")).toBeTruthy();
    expect(within(brief).getByText("Senior Data Engineer · Screening")).toBeTruthy();
    expect(within(brief).getByText("No open promises.")).toBeTruthy();
    expect(await screen.findByText("No calls yet.")).toBeTruthy();
  });

  it("logs a call with a promise once, and the briefing shows it", async () => {
    const fake = api();
    renderScreens(screens, path);
    fireEvent.click(await screen.findByRole("button", { name: "Log a call" }));
    const form = screen.getByRole("form", { name: "New call" });
    fill(form, "When", "2026-12-08T10:00");
    fireEvent.click(within(form).getByLabelText("Senior Data Engineer"));
    fill(form, "Rate I quoted", "$70/hr C2C");
    fill(form, "Availability I gave", "2 weeks notice");
    fill(form, "RTR given", "yes");
    fill(form, "Notes (only you see them)", "End client is Example Bank.");
    fireEvent.click(within(form).getByRole("button", { name: "Add a promise" }));
    fill(form, "Who owes it", "them");
    fill(form, "What was promised", "Send the RTR form");
    fill(form, "By when", "2026-12-10");
    const save = within(form).getByRole("button", { name: "Save call" });
    fireEvent.click(save);
    fireEvent.click(save);

    const brief = await briefing();
    expect(await within(brief).findByText("$70/hr C2C")).toBeTruthy();
    expect(within(brief).getByText("Them: Send the RTR form")).toBeTruthy();
    expect(fake.sent).toHaveLength(1);
    expect(fake.keys[0]).toMatch(/^[0-9a-f-]{36}$/);
    expect(fake.sent[0]).toMatchObject({
      called_at: new Date("2026-12-08T10:00").toISOString(),
      application_ids: [application.id],
      rtr_given: true,
      promises: [{ who_owes: "them", text: "Send the RTR form", due_on: "2026-12-10" }],
    });
    const history = screen.getByRole("region", { name: "Calls with Priya Raman" });
    expect(within(history).getByText(/RTR given/)).toBeTruthy();
  });

  it("warns when the rate told last differs from the one before", async () => {
    api(
      makeCall({ id: "c1", called_at: "2026-12-01T16:00:00Z", told_rate: "$65/hr C2C" }),
      makeCall({ id: "c2", called_at: "2026-12-08T16:00:00Z", told_rate: "$70/hr C2C" }),
    );
    renderScreens(screens, path);
    const brief = await briefing();
    expect(
      await within(brief).findByText(
        "Before that you told them $65/hr C2C. Say the same, or explain why it changed.",
      ),
    ).toBeTruthy();
  });

  it("marks a promise done with the loaded version", async () => {
    const promise = {
      id: "p1",
      call_id: "c1",
      who_owes: "me" as const,
      text: "Send my resume",
      due_on: null,
      done_at: null,
      created_at: "2026-12-08T16:30:00Z",
      version: 1,
    };
    const fake = api(makeCall({ id: "c1", promises: [promise] }));
    renderScreens(screens, path);
    const brief = await briefing();
    fireEvent.click(await within(brief).findByRole("button", { name: "Done: Send my resume" }));
    expect(await within(brief).findByText("No open promises.")).toBeTruthy();
    expect(fake.calls[0]?.promises[0]?.version).toBe(2);
  });

  it("says what to fix and sends nothing", async () => {
    const fake = api();
    renderScreens(screens, path);
    fireEvent.click(await screen.findByRole("button", { name: "Log a call" }));
    const form = screen.getByRole("form", { name: "New call" });
    fill(form, "When", "");
    fireEvent.click(within(form).getByRole("button", { name: "Add a promise" }));
    fill(form, "By when", "2026-12-10");
    fireEvent.click(within(form).getByRole("button", { name: "Save call" }));
    expect(within(form).getByText("Pick when the call was.")).toBeTruthy();
    expect(within(form).getByText("Write what was promised.")).toBeTruthy();
    expect(fake.sent).toHaveLength(0);
  });

  it("says when the briefing or the calls could not load", async () => {
    api();
    const failing = () =>
      HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 });
    server.use(
      http.get("/api/v1/contacts/:id/briefing", failing),
      http.get("/api/v1/contacts/:id/calls", failing),
    );
    renderScreens(screens, path);
    expect(await screen.findByText(/The briefing could not be loaded/)).toBeTruthy();
    expect(await screen.findByText(/Calls could not be loaded/)).toBeTruthy();
  });

  it("deletes a call after the user confirms", async () => {
    const fake = api(makeCall());
    const asked: string[] = [];
    Object.assign(window, { confirm: (text: string) => asked.push(text) > 0 });
    renderScreens(screens, path);
    const history = await screen.findByRole("region", { name: "Calls with Priya Raman" });
    fireEvent.click(await within(history).findByRole("button", { name: /^Delete the call of/ }));
    expect(await within(history).findByText("No calls yet.")).toBeTruthy();
    expect(fake.calls).toHaveLength(0);
    expect(asked).toHaveLength(1);
  });
});
