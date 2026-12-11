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
  renderScreens({ "/applications": ApplicationsPage }, "/applications?view=table");
  fireEvent.click(await screen.findByRole("button", { name: "Rounds for Senior Data Engineer" }));
  return screen.findByRole("region", { name: "Rounds for Senior Data Engineer" });
}

describe("Debrief after a round", () => {
  it("is offered only once the round has started", async () => {
    api(makeRound({ starts_at: inDays(2), ends_at: null }));
    const panel = await openRounds();
    expect(await within(panel).findByText("Interview-day checklist (0 of 4)")).toBeTruthy();
    expect(within(panel).queryByText("Debrief after the round")).toBeNull();
  });

  it("saves the debrief and its promises, and shows open promises", async () => {
    const fake = api(makeRound({ starts_at: inDays(-1), ends_at: null }));
    const panel = await openRounds();

    fireEvent.click(await within(panel).findByText("Debrief after the round"));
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
        interviewer: null,
        marks: [],
        promises: [{ text: "Send a code sample", due_on: "2027-01-08", done: false }],
      }),
    );
    const open = await within(panel).findByRole("list", { name: "Promises you made" });
    expect(open.textContent).toContain("Send a code sample");
  });

  it("marks questions that felt weak, tags them with a skill, and keeps the interviewer", async () => {
    const round = makeRound({
      starts_at: inDays(-1),
      ends_at: null,
      debrief: {
        questions: "Why Kafka?",
        marks: [{ question: "Why Kafka?", skill: "Kafka", weak: true, reviews: 2 }],
      },
    });
    const fake = api(round);
    server.use(
      http.get(`/api/v1/rounds/${round.id}/prep`, () =>
        HttpResponse.json({
          minutes: 480,
          hidden: false,
          steps: [],
          ask_them: [],
          skills: [{ skill: "Spark", level: "proven" }],
        }),
      ),
    );
    const panel = await openRounds();
    fireEvent.click(await within(panel).findByText("Debrief after the round"));
    const form = within(panel).getByRole("form", { name: "Debrief" });
    fireEvent.change(within(form).getByLabelText("Questions they asked (one per line)"), {
      target: { value: "Why Kafka?\n  How do you test Spark jobs?\n\n" },
    });
    const second = within(form).getByRole("group", { name: "How do you test Spark jobs?" });
    fireEvent.click(within(second).getByLabelText("Felt weak"));
    const skill = within(second).getByLabelText("Skill");
    fireEvent.focus(skill);
    await waitFor(() =>
      expect(form.querySelector("datalist option")?.getAttribute("value")).toBe("Spark"),
    );
    fireEvent.change(skill, { target: { value: " Spark " } });
    fireEvent.change(within(form).getByLabelText(/Interviewer and how to reach them/), {
      target: { value: "Sam, sam@example.com" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Save debrief" }));

    await waitFor(() =>
      expect(fake.rounds[0]?.debrief).toMatchObject({
        interviewer: "Sam, sam@example.com",
        marks: [
          { question: "Why Kafka?", skill: "Kafka", weak: true, reviews: 2 },
          { question: "How do you test Spark jobs?", skill: "Spark", weak: true, reviews: 0 },
        ],
      }),
    );
  });

  it("refuses a due date without the promise and sends nothing", async () => {
    const fake = api(makeRound({ starts_at: inDays(-1), ends_at: null }));
    const panel = await openRounds();
    fireEvent.click(await within(panel).findByText("Debrief after the round"));
    const form = within(panel).getByRole("form", { name: "Debrief" });
    fireEvent.click(within(form).getByRole("button", { name: "Add a promise" }));
    fireEvent.change(within(form).getByLabelText("Due date for promise 1"), {
      target: { value: "2027-01-08" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Save debrief" }));

    expect(await within(form).findByText("Write what you promised, or remove it.")).toBeTruthy();
    expect(fake.rounds[0]?.debrief).toBeUndefined();
  });

  it("shows the notes to send from the server, copies them, and marks one sent", async () => {
    const round = makeRound({ starts_at: inDays(-1), ends_at: null });
    const fake = api(round);
    const copied: string[] = [];
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: (text: string) => Promise.resolve(void copied.push(text)) },
    });
    let sent = false;
    server.use(
      http.get(`/api/v1/rounds/${round.id}/drafts`, () =>
        HttpResponse.json(
          sent
            ? {}
            : {
                thank_you: {
                  subject: "Thank you",
                  body: "Hello Lina, thank you.",
                  due_on: "2027-01-01",
                },
              },
        ),
      ),
    );
    const panel = await openRounds();

    const note = await within(panel).findByRole("group", { name: "Thank-you note to send" });
    expect(within(note).getByDisplayValue("Hello Lina, thank you.")).toBeTruthy();
    expect(
      within(panel).getByRole("link", { name: "Add to calendar (.ics)" }).getAttribute("href"),
    ).toBe(`/api/v1/rounds/${round.id}/calendar.ics`);
    fireEvent.click(within(note).getByRole("button", { name: "Copy note" }));
    expect(await within(note).findByText("Copied. CareerOS never sends it.")).toBeTruthy();
    expect(copied).toEqual(["Hello Lina, thank you."]);
    sent = true;
    fireEvent.click(within(note).getByRole("button", { name: "Mark as sent" }));
    await waitFor(() => expect(fake.rounds[0]?.debrief?.thank_you_sent).toBe(true));
    await waitFor(() =>
      expect(within(panel).queryByRole("group", { name: "Thank-you note to send" })).toBeNull(),
    );
  });

  it("marks a follow-up sent with today's date", async () => {
    const round = makeRound({
      starts_at: inDays(-9),
      ends_at: null,
      debrief: { thank_you_sent: true },
    });
    const fake = api(round);
    server.use(
      http.get(`/api/v1/rounds/${round.id}/drafts`, () =>
        HttpResponse.json({
          follow_up: { subject: "Following up", body: "Any update?", due_on: "2027-01-01" },
        }),
      ),
    );
    const panel = await openRounds();
    const note = await within(panel).findByRole("group", { name: "Follow-up note to send" });
    fireEvent.click(within(note).getByRole("button", { name: "Mark as sent" }));
    await waitFor(() =>
      expect(fake.rounds[0]?.debrief?.follow_ups_sent).toEqual([
        new Date().toLocaleDateString("en-CA"),
      ]),
    );
    expect(fake.rounds[0]?.debrief?.thank_you_sent).toBe(true);
  });

  it("says so when the note cannot be copied, and shows only one thank-you draft", async () => {
    const round = makeRound({ starts_at: inDays(-1), ends_at: null });
    api(round);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: () => Promise.reject(new Error("no")) },
    });
    server.use(
      http.get(`/api/v1/rounds/${round.id}/drafts`, () =>
        HttpResponse.json({
          thank_you: { subject: "Thank you", body: "Hello Lina.", due_on: "2027-01-01" },
        }),
      ),
    );
    const panel = await openRounds();
    const note = await within(panel).findByRole("group", { name: "Thank-you note to send" });
    fireEvent.click(within(note).getByRole("button", { name: "Copy note" }));
    expect(
      await within(note).findByText("Could not copy. Select the text and copy it."),
    ).toBeTruthy();
    fireEvent.click(within(panel).getByText("Debrief after the round"));
    expect(within(panel).queryByLabelText("Thank-you draft")).toBeNull();
    expect(within(panel).queryByRole("button", { name: "Copy draft" })).toBeNull();
  });
});
