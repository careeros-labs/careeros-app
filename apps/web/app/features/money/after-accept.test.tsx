import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { AfterAccept } from "./after-accept";

const withdrawals = [
  {
    application_id: "a1",
    job_title: "Data Analyst",
    company: "Example Bank",
    stage: "interview",
    subject: "Withdrawing my application: Data Analyst",
    body: "I am withdrawing my application.",
  },
];
const reply = (until: string | null) => ({
  autopilot: { paused: false, suggested_until: until, pause_path: "/api/v1/autopilot/pause" },
  withdrawals,
});

function fake(until: string | null, answer: { paused: boolean }) {
  const sent: unknown[] = [];
  server.use(
    http.get("/api/v1/offers/o1/after-accept", () => HttpResponse.json(reply(until))),
    http.post("/api/v1/autopilot/pause", async ({ request }) => {
      sent.push(await request.json());
      return HttpResponse.json(answer);
    }),
  );
  return sent;
}

const open = () => renderScreens({ "/": () => <AfterAccept offerId="o1" /> }, "/");

describe("After accepting an offer", () => {
  it("pauses autopilot only on a click, shows drafts, and says paused from the answer", async () => {
    const sent = fake("2999-01-31", { paused: true });
    open();
    const button = await screen.findByRole("button", { name: "Pause autopilot" });
    expect(sent).toEqual([]);
    expect(screen.getByLabelText("Note for Data Analyst")).toBeTruthy();
    expect(screen.getByText(/Nothing is sent from here/)).toBeTruthy();
    fireEvent.click(button);
    await waitFor(() => expect(sent).toEqual([{ until: "2999-01-31" }]));
    expect(await screen.findByText("Autopilot is paused until 2999-01-31.")).toBeTruthy();
  });

  it("with no start date sends nothing until a date is chosen", async () => {
    const sent = fake(null, { paused: true });
    open();
    expect(await screen.findByLabelText("Pause until")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Pause autopilot" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Pause until"), { target: { value: "2999-02-01" } });
    fireEvent.click(await screen.findByRole("button", { name: "Pause autopilot" }));
    await waitFor(() => expect(sent).toEqual([{ until: "2999-02-01" }]));
  });

  it("does not say paused when the answer says it is not", async () => {
    fake("2999-01-31", { paused: false });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Pause autopilot" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Autopilot is NOT paused.");
    expect(screen.queryByText(/Autopilot is paused/)).toBeNull();
    expect(screen.getByRole("button", { name: "Pause autopilot" })).toBeTruthy();
  });
});
