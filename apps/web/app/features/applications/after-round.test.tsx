import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { applicationPage, makeApplication } from "../../mocks/applications";
import { makeRound, roundsApi } from "../../mocks/rounds";
import { renderScreens, server } from "../../mocks/test-server";
import { ApplicationsPage } from "./applications-page";

const application = makeApplication({ stage: "interview" });
const DAY = 86_400_000;
const inDays = (days: number) => new Date(Date.now() + days * DAY).toISOString();

function api(...rounds: ReturnType<typeof makeRound>[]) {
  server.use(
    http.get("/api/v1/applications", () => HttpResponse.json(applicationPage([application]))),
  );
  const fake = roundsApi((id) => (id === application.id ? application.job : undefined));
  fake.rounds.push(...rounds);
  server.use(...fake.handlers);
  return fake;
}

async function openRounds() {
  renderScreens({ "/applications": ApplicationsPage }, "/applications");
  fireEvent.click(await screen.findByRole("button", { name: "Rounds for Senior Data Engineer" }));
  return screen.findByRole("region", { name: "Rounds for Senior Data Engineer" });
}

describe("Interview-day checklist", () => {
  it("saves a tick at once, with the loaded version", async () => {
    const fake = api(makeRound({ starts_at: inDays(1), ends_at: null, version: 3 }));
    const sent: (string | null)[] = [];
    server.events.on("request:start", ({ request }) => {
      if (request.method === "PATCH") sent.push(request.headers.get("If-Match"));
    });
    const panel = await openRounds();

    fireEvent.click(await within(panel).findByText("Interview-day checklist (0 of 4)"));
    fireEvent.click(within(panel).getByLabelText("I use no AI during the interview"));

    await waitFor(() => expect(fake.rounds[0]?.checklist).toEqual(["no_ai"]));
    expect(sent).toEqual(['"3"']);
    expect(await within(panel).findByText("Interview-day checklist (1 of 4)")).toBeTruthy();
    expect(
      within(panel).getByLabelText<HTMLInputElement>("I use no AI during the interview").checked,
    ).toBe(true);
    server.events.removeAllListeners();
  });
});

describe("Debrief after a round", () => {
  it("is offered only once the round has started", async () => {
    api(makeRound({ starts_at: inDays(2), ends_at: null }));
    const panel = await openRounds();
    expect(await within(panel).findByText("Interview-day checklist (0 of 4)")).toBeTruthy();
    expect(within(panel).queryByText("Debrief and thank-you note")).toBeNull();
  });

  it("saves the debrief and its promises, shows open promises, and drafts a thank-you", async () => {
    const fake = api(makeRound({ starts_at: inDays(-1), ends_at: null }));
    const copied: string[] = [];
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: (text: string) => Promise.resolve(void copied.push(text)) },
    });
    const panel = await openRounds();

    fireEvent.click(await within(panel).findByText("Debrief and thank-you note"));
    const form = within(panel).getByRole("form", { name: "Debrief" });
    fireEvent.change(within(form).getByLabelText("What went well"), {
      target: { value: "Explained the migration." },
    });
    fireEvent.change(within(form).getByLabelText(/One thing you talked about/), {
      target: { value: "their streaming pipelines" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Add a promise" }));
    fireEvent.change(within(form).getByLabelText("Promise 1"), {
      target: { value: "Send a code sample" },
    });
    fireEvent.change(within(form).getByLabelText("Due date for promise 1"), {
      target: { value: "2027-01-08" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Save debrief" }));

    await waitFor(() =>
      expect(fake.rounds[0]?.debrief).toEqual({
        went_well: "Explained the migration.",
        questions: null,
        topic: "their streaming pipelines",
        promises: [{ text: "Send a code sample", due_on: "2027-01-08", done: false }],
      }),
    );
    const open = await within(panel).findByRole("list", { name: "Promises you made" });
    expect(open.textContent).toContain("Send a code sample");

    const draft = within(panel).getByLabelText<HTMLTextAreaElement>("Thank-you draft");
    expect(draft.readOnly).toBe(true);
    expect(draft.value).toContain("Hi Lina,");
    expect(draft.value).toContain("the Senior Data Engineer role at Acme Analytics");
    expect(draft.value).toContain("learning about their streaming pipelines.");
    expect(draft.value).toContain("Best,\nRavi");
    fireEvent.click(within(panel).getByRole("button", { name: "Copy draft" }));
    expect(await within(panel).findByText("Copied. CareerOS never sends it.")).toBeTruthy();
    expect(copied).toEqual([draft.value]);
  });

  it("refuses a due date without the promise and sends nothing", async () => {
    const fake = api(makeRound({ starts_at: inDays(-1), ends_at: null }));
    const panel = await openRounds();
    fireEvent.click(await within(panel).findByText("Debrief and thank-you note"));
    const form = within(panel).getByRole("form", { name: "Debrief" });
    fireEvent.click(within(form).getByRole("button", { name: "Add a promise" }));
    fireEvent.change(within(form).getByLabelText("Due date for promise 1"), {
      target: { value: "2027-01-08" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Save debrief" }));

    expect(await within(form).findByText("Write what you promised, or remove it.")).toBeTruthy();
    expect(fake.rounds[0]?.debrief).toBeUndefined();
  });
});
