import type { BridgeWorkOut } from "@careeros/api-client";
import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeJob, toCard } from "../../mocks/jobs";
import { renderScreens, server } from "../../mocks/test-server";
import { BridgeWork } from "./bridge-work";

const NOTE = "Based on the work status you gave. General information, not legal advice.";

function fake(answer: BridgeWorkOut) {
  server.use(http.get("/api/v1/bridge-work", () => HttpResponse.json(answer)));
}

function open() {
  return renderScreens({ "/": BridgeWork }, "/");
}

describe("Bridge work", () => {
  it("lists each passing job with a link and the one line why it passed", async () => {
    const job = toCard(makeJob({ title: "Python Developer (W2 contract)" }));
    fake({
      items: [{ job, why: "Contract, remote. Your work status (Green card) fits: W2 contract." }],
      work_status_set: true,
      note: NOTE,
    });
    open();
    const link = await screen.findByRole("link", { name: "Python Developer (W2 contract)" });
    expect(link.getAttribute("href")).toBe(`/jobs/${job.id}`);
    expect(
      screen.getByText("Contract, remote. Your work status (Green card) fits: W2 contract."),
    ).toBeTruthy();
    expect(screen.getByText(NOTE)).toBeTruthy();
  });

  it("asks for the work status first and never guesses it", async () => {
    fake({ items: [], work_status_set: false, note: NOTE });
    open();
    expect(
      await screen.findByText(
        "Add your work status in your profile first. CareerOS never guesses it.",
      ),
    ).toBeTruthy();
  });

  it("says the saved work status waits for Still true, instead of asking to set it", async () => {
    fake({ items: [], work_status_set: true, legal_reconfirm_due: true, note: NOTE });
    open();
    expect(
      await screen.findByText(
        "Your work status waits for you to tap Still true on Today. Until then nothing shows here.",
      ),
    ).toBeTruthy();
  });

  it("says so when nothing passes", async () => {
    fake({ items: [], work_status_set: true, note: NOTE });
    open();
    expect(
      await screen.findByText(
        "No saved contract, temporary or part-time job passes all your choices right now.",
      ),
    ).toBeTruthy();
  });
});
