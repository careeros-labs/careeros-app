import type { EvidenceInterviewOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { Interview } from "./interview";

// Fictional skills and answers for the tests only.
const ASKED: EvidenceInterviewOut = {
  skills: [
    { skill: "Kafka", jobs: 4, level: "mentioned" },
    { skill: "Spark", jobs: 1, level: "none" },
  ],
  questions: [
    { key: "built", text: "What did you build or change with {skill}?", required: true },
    { key: "tools_how", text: "Which tools did you use, and how?", required: true },
    {
      key: "result",
      text: "What changed after? Give a number only if you know it.",
      required: true,
    },
    { key: "collaboration", text: "Who did you work with?", required: false },
    { key: "challenge", text: "What was hard, and how did you solve it?", required: false },
  ],
};

function fake(asked: EvidenceInterviewOut) {
  const sent: unknown[] = [];
  server.use(
    http.get("/api/v1/evidence/interview", () => HttpResponse.json(asked)),
    http.post("/api/v1/evidence/interview", async ({ request }) => {
      sent.push(await request.json());
      return HttpResponse.json({}, { status: 201 });
    }),
  );
  return sent;
}

function open() {
  return renderScreens({ "/evidence": Interview }, "/evidence");
}

function fill(form: HTMLElement, label: string, value: string) {
  fireEvent.change(within(form).getByLabelText(label), { target: { value } });
}

describe("Guided interview", () => {
  it("lists the skills jobs ask for and saves the answers about one as a draft", async () => {
    const sent = fake(ASKED);
    open();
    expect(await screen.findByText(/4 matching jobs name it, proof now mentioned/)).toBeTruthy();
    expect(screen.getByText(/1 matching job names it, proof now none/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Answer questions about Kafka" }));
    const form = screen.getByRole("form", { name: "Questions about Kafka" });
    fill(form, "What did you build or change with Kafka?", " A payments event stream. ");
    fill(form, "Which tools did you use, and how?", "Kafka Streams for joins.");
    fill(form, "What changed after? Give a number only if you know it.", "Fewer late payments.");
    fill(form, "What was hard, and how did you solve it? (optional)", "Ordering; keyed topics.");
    fireEvent.click(within(form).getByRole("button", { name: "Save as a draft" }));
    await waitFor(() =>
      expect(sent).toEqual([
        {
          skill: "Kafka",
          built: "A payments event stream.",
          tools_how: "Kafka Streams for joins.",
          result: "Fewer late payments.",
          challenge: "Ordering; keyed topics.",
        },
      ]),
    );
    expect(
      await screen.findByText("Saved a draft about Kafka. Confirm it above when it reads right."),
    ).toBeTruthy();
    expect(screen.queryByRole("form", { name: "Questions about Kafka" })).toBeNull();
  });

  it("needs the three required answers, and Not now closes without saving", async () => {
    const sent = fake(ASKED);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Answer questions about Spark" }));
    const form = screen.getByRole("form", { name: "Questions about Spark" });
    fill(form, "What did you build or change with Spark?", "Nightly joins.");
    fireEvent.click(within(form).getByRole("button", { name: "Save as a draft" }));
    expect(
      await within(form).findByText("Answer the three questions that are not marked optional."),
    ).toBeTruthy();
    fireEvent.click(within(form).getByRole("button", { name: "Not now" }));
    expect(screen.queryByRole("form", { name: "Questions about Spark" })).toBeNull();
    expect(sent).toEqual([]);
  });

  it("plans a small project instead when the person has not done it", async () => {
    fake(ASKED);
    const planned: unknown[] = [];
    server.use(
      http.post("/api/v1/projects/briefs", async ({ request }) => {
        planned.push(await request.json());
        return HttpResponse.json({}, { status: 201 });
      }),
    );
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Answer questions about Spark" }));
    fireEvent.click(
      screen.getByRole("button", { name: "I have not done this: plan a small project" }),
    );
    await waitFor(() => expect(planned).toEqual([{ skill: "Spark" }]));
    expect(
      await screen.findByText("Planned a small project for Spark; see it below."),
    ).toBeTruthy();
  });

  it("says so when no skill needs proof", async () => {
    fake({ ...ASKED, skills: [] });
    open();
    expect(
      await screen.findByText("Your matching jobs ask for no skill that lacks a confirmed story."),
    ).toBeTruthy();
  });
});
