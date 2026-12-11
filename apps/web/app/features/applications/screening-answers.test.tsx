import type { ScreeningAnswersOut } from "@careeros/api-client";
import { fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { ScreeningAnswers } from "./screening-answers";

// Fictional: Ravi's story at Example Bank.
const APP = "0193b0a0-0000-7000-8000-0000000000a1";
const LINE = "Rewrote the joins in Spark and partitioned by day.";
const ANSWER: ScreeningAnswersOut = {
  ai: "off",
  items: [
    {
      question: "Describe your Spark experience.",
      kind: "answer",
      text: LINE,
      certainty: "sure",
      reworded: false,
      evidence: [{ id: "0193b0a0-0000-7000-8000-0000000000e1", quote: LINE, verified: true }],
    },
    {
      question: "Do you need visa sponsorship?",
      kind: "legal",
      text: "legal: answered by code only",
      certainty: null,
      reworded: false,
      evidence: [],
    },
    {
      question: "Describe your Kubernetes work.",
      kind: "no_evidence",
      text: null,
      certainty: null,
      reworded: false,
      evidence: [],
    },
  ],
};

function open(answer: ScreeningAnswersOut) {
  const sent: unknown[] = [];
  server.use(
    http.post("/api/v1/applications/:id/screening-answers", async ({ request }) => {
      sent.push(await request.json());
      return HttpResponse.json(answer);
    }),
  );
  renderScreens({ "/": () => <ScreeningAnswers applicationId={APP} /> }, "/");
  return sent;
}

describe("Screening questions", () => {
  it("shows each draft with its word and the line it quotes, and sends only the questions", async () => {
    const sent = open(ANSWER);
    fireEvent.change(screen.getByLabelText(/one per line/), {
      target: {
        value:
          "Describe your Spark experience.\nDo you need visa sponsorship?\nDescribe your Kubernetes work.",
      },
    });
    fireEvent.click(screen.getByRole("button", { name: "Draft answers from my stories" }));
    expect(await screen.findByText(/Sure: your own confirmed words/)).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "Describe your Spark experience." })).toHaveProperty(
      "value",
      LINE,
    );
    expect(screen.getByText(`“${LINE}”`)).toBeTruthy();
    expect(screen.getByText(/legal or work-status question/)).toBeTruthy();
    expect(screen.getByText(/None of your stories fits/)).toBeTruthy();
    expect(screen.getByText(/no model was used/)).toBeTruthy();
    expect(sent).toEqual([
      {
        questions: [
          { question: "Describe your Spark experience." },
          { question: "Do you need visa sponsorship?" },
          { question: "Describe your Kubernetes work." },
        ],
      },
    ]);
  });

  it("calls a model rewording an estimate, and the text can be edited", async () => {
    open({
      ai: "used",
      items: [
        {
          ...(ANSWER.items[0] as NonNullable<(typeof ANSWER.items)[0]>),
          certainty: "estimate",
          reworded: true,
          text: "I rewrote the joins in Spark.",
        },
      ],
    });
    fireEvent.change(screen.getByLabelText(/one per line/), {
      target: { value: "Describe your Spark experience." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Draft answers from my stories" }));
    expect(await screen.findByText(/Estimate: reworded by the model/)).toBeTruthy();
    const box = screen.getByRole("textbox", { name: "Describe your Spark experience." });
    fireEvent.change(box, { target: { value: "I rewrote the joins in Spark. Daily." } });
    expect(box).toHaveProperty("value", "I rewrote the joins in Spark. Daily.");
  });
});
