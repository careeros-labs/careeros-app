import type { BriefOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { Briefs } from "./briefs";

// Fictional briefs for the tests only.
function brief(over: Partial<BriefOut>): BriefOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000b1",
    skill: "Kafka",
    status: "planned",
    goal: "Build a small data pipeline with Kafka that answers one question.",
    steps: ["Pick a public data set.", "Load it with Kafka.", "Write a README."],
    show: "A public repository with the README.",
    hours: 12,
    evidence_id: null,
    version: 1,
    created_at: "2026-12-10T00:00:00Z",
    updated_at: "2026-12-10T00:00:00Z",
    ...over,
  };
}

const QUESTIONS = [
  { key: "built", text: "What did you build or change with {skill}?", required: true },
  { key: "tools_how", text: "Which tools did you use, and how?", required: true },
  { key: "result", text: "What changed after? Give a number only if you know it.", required: true },
] as const;

type Sent = { what: string; body: unknown; ifMatch?: string | null };

function fake(items: BriefOut[]) {
  const sent: Sent[] = [];
  server.use(
    http.get("/api/v1/projects/briefs", () => HttpResponse.json({ items })),
    http.get("/api/v1/evidence/interview", () =>
      HttpResponse.json({ skills: [], questions: QUESTIONS }),
    ),
    http.patch("/api/v1/projects/briefs/:id", async ({ request }) => {
      sent.push({
        what: "patch",
        body: await request.json(),
        ifMatch: request.headers.get("If-Match"),
      });
      return HttpResponse.json(brief({ status: "in_progress", version: 2 }));
    }),
    http.delete("/api/v1/projects/briefs/:id", ({ params }) => {
      sent.push({ what: `delete ${params.id}`, body: null });
      return new HttpResponse(null, { status: 204 });
    }),
    http.post("/api/v1/projects/briefs/:id/done", async ({ request }) => {
      sent.push({ what: "done", body: await request.json() });
      return HttpResponse.json(brief({ status: "done", version: 2 }));
    }),
  );
  return sent;
}

function open() {
  return renderScreens({ "/": Briefs }, "/");
}

describe("Project briefs", () => {
  it("shows the plan and marks it started with its version", async () => {
    const sent = fake([brief({})]);
    open();
    const card = await screen.findByRole("article", { name: "Kafka: Planned" });
    expect(
      within(card)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(["Pick a public data set.", "Load it with Kafka.", "Write a README."]);
    expect(within(card).getByText("About 12 hours (a rough guess).")).toBeTruthy();
    fireEvent.click(within(card).getByRole("button", { name: "I started" }));
    await waitFor(() =>
      expect(sent).toEqual([{ what: "patch", body: { status: "in_progress" }, ifMatch: '"1"' }]),
    );
  });

  it("asks the interview questions when done and sends the answers", async () => {
    const sent = fake([brief({ status: "in_progress", version: 2 })]);
    open();
    const card = await screen.findByRole("article", { name: "Kafka: In progress" });
    expect(within(card).queryByRole("button", { name: "I started" })).toBeNull();
    fireEvent.click(within(card).getByRole("button", { name: "It is done" }));
    const form = within(card).getByRole("form", { name: "Your result for Kafka" });
    for (const [label, value] of [
      ["What did you build or change with Kafka?", "A 311 calls pipeline."],
      ["Which tools did you use, and how?", "Kafka topics per call type."],
      ["What changed after? Give a number only if you know it.", "Loads in 4 minutes."],
    ]) {
      fireEvent.change(within(form).getByLabelText(label!), { target: { value } });
    }
    fireEvent.click(within(form).getByRole("button", { name: "Save as a draft" }));
    await waitFor(() =>
      expect(sent).toEqual([
        {
          what: "done",
          body: {
            built: "A 311 calls pipeline.",
            tools_how: "Kafka topics per call type.",
            result: "Loads in 4 minutes.",
          },
        },
      ]),
    );
  });

  it("says a done brief waits as a draft, and what to do when there are none", async () => {
    fake([brief({ status: "done", evidence_id: "0193b0a0-0000-7000-8000-0000000000e9" })]);
    open();
    const card = await screen.findByRole("article", { name: "Kafka: Done" });
    expect(within(card).getByText(/Its story waits in your drafts above/)).toBeTruthy();
    expect(
      within(card)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["Remove plan"]);
  });

  it("removes a plan only after a second click", async () => {
    const sent = fake([brief({})]);
    open();
    const card = await screen.findByRole("article", { name: "Kafka: Planned" });
    fireEvent.click(within(card).getByRole("button", { name: "Remove plan" }));
    expect(sent).toEqual([]);
    fireEvent.click(within(card).getByRole("button", { name: "Yes, remove this plan" }));
    await waitFor(() =>
      expect(sent).toEqual([{ what: "delete 0193b0a0-0000-7000-8000-0000000000b1", body: null }]),
    );
  });

  it("explains the empty list", async () => {
    fake([]);
    open();
    expect(await screen.findByText(/No projects yet/)).toBeTruthy();
  });
});
