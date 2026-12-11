import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { createRef } from "react";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../mocks/test-server";
import { AssistantDialog } from "./assistant-dialog";

const dialog = createRef<HTMLDialogElement>();

function open() {
  renderScreens({ "/": () => <AssistantDialog ref={dialog} /> }, "/");
  dialog.current?.showModal();
}

const ANSWER = {
  answer: "One job fits: Spark Engineer at Example Co.",
  certainty: "Fairly sure",
  tools_used: [
    { tool: "search_jobs", args: { q: "spark" }, summary: "Searched your jobs: 1 jobs shown" },
  ],
  drafts: [{ kind: "reply", subject: "Re: Spark role", body: "Hi, I am interested." }],
};

function ask(question: string) {
  fireEvent.change(screen.getByLabelText("Ask CareerOS"), { target: { value: question } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
}

describe("AssistantDialog", () => {
  it("sends the question and shows the answer, the tools used and the draft", async () => {
    let sent: unknown = null;
    server.use(
      http.post("/api/v1/assistant/ask", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(ANSWER);
      }),
    );
    open();
    ask("show C2C Spark jobs over $75");
    expect(await screen.findByText(ANSWER.answer)).toBeTruthy();
    expect(sent).toEqual({ question: "show C2C Spark jobs over $75" });
    expect(screen.getByText(/search_jobs/)).toBeTruthy();
    expect(screen.getByText(/Searched your jobs/)).toBeTruthy();
    expect((screen.getByLabelText("Draft: Re: Spark role") as HTMLTextAreaElement).value).toBe(
      "Hi, I am interested.",
    );
    expect(screen.getByText(/Nothing was sent/)).toBeTruthy();
  });

  it("always says it is an AI and puts a fact word on the answer, never an action word", async () => {
    server.use(http.post("/api/v1/assistant/ask", () => HttpResponse.json(ANSWER)));
    open();
    expect(screen.getByText("This is an AI tool; check facts before you act.")).toBeTruthy();
    ask("show Spark jobs");
    const word = await screen.findByText("Fairly sure");
    expect(word.closest("section")?.textContent).not.toMatch(/Safe to fill|Check\b/);
  });

  it("shows no fact word on a draft with nothing to be sure of", async () => {
    server.use(
      http.post("/api/v1/assistant/ask", () =>
        HttpResponse.json({ ...ANSWER, certainty: null, tools_used: [] }),
      ),
    );
    open();
    ask("draft a reply");
    await screen.findByText(ANSWER.answer);
    expect(screen.queryByText("Fairly sure")).toBeNull();
  });

  it("says plainly when the daily allowance is used up", async () => {
    server.use(
      http.post("/api/v1/assistant/ask", () =>
        HttpResponse.json(
          { error: { code: "usage_limit_reached", message: "x", details: {}, request_id: "r" } },
          { status: 429 },
        ),
      ),
    );
    open();
    ask("hello");
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/allowance/));
  });

  it("says plainly when the free model is not running", async () => {
    server.use(
      http.post("/api/v1/assistant/ask", () =>
        HttpResponse.json(
          { error: { code: "ai_unavailable", message: "x", details: {}, request_id: "r" } },
          { status: 503 },
        ),
      ),
    );
    open();
    ask("hello");
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/not installed yet/));
  });
});
