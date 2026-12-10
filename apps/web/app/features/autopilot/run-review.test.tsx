import type { RunOut, RunReviewOut } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeRun } from "../../mocks/autopilot";
import { renderScreens, server } from "../../mocks/test-server";
import { RunRow } from "./run-row";

const RUN = makeRun();
const REVIEW_URL = `/api/v1/autopilot/runs/${RUN.id}/review`;

// What applying would use, for a made-up person.
const review: RunReviewOut = {
  run: RUN,
  resume: { kind: "newest_upload", id: "0193b0a0-0000-7000-8000-0000000000c1", name: "lina.pdf" },
  answers: [
    {
      key: "desired_rate",
      label: "What is your desired hourly rate?",
      answer: "$80/hr C2C",
      source: "profile",
      legal: false,
      needs_reconfirm: false,
    },
    {
      key: "us_citizen",
      label: "Are you a US citizen?",
      answer: "No",
      source: "profile",
      legal: true,
      needs_reconfirm: false,
    },
    {
      key: "authorized_to_work",
      label: "Are you legally authorized to work in the United States?",
      answer: null,
      source: "needs_you",
      legal: true,
      needs_reconfirm: true,
    },
    {
      key: "sponsorship",
      label: "Will you now or in the future require visa sponsorship?",
      answer: null,
      source: "needs_you",
      legal: true,
      needs_reconfirm: false,
    },
  ],
  if_ignored: "If you do nothing, we will not apply.",
};

function show(run: RunOut) {
  renderScreens(
    {
      "/autopilot": () => (
        <ul>
          <RunRow run={run} />
        </ul>
      ),
    },
    "/autopilot",
  );
}

describe("Reviewing a prepared application", () => {
  it("shows the resume, where each answer comes from, and that nothing happens by itself", async () => {
    server.use(http.get(REVIEW_URL, () => HttpResponse.json(review)));
    show(RUN);
    const apply = screen.getByRole("link", { name: /Open to apply myself/ });
    expect(apply.getAttribute("href")).toBe(RUN.job.apply_url);
    expect(screen.getByText("We never submit for you.")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Review what we prepared" }));
    expect(await screen.findByText("If you do nothing, we will not apply.")).toBeTruthy();
    expect(screen.getByText(/Your newest resume: lina\.pdf/)).toBeTruthy();
    const answers = screen.getByRole("list", { name: "Answers for the form" });
    const rate = within(answers).getByText("What is your desired hourly rate?").closest("li");
    expect(rate?.textContent).toContain("$80/hr C2C");
    expect(rate?.textContent).toContain("Sure · from your profile");
    const visa = within(answers)
      .getByText(/require visa sponsorship/)
      .closest("li");
    expect(visa?.textContent).toContain("You answer this on the form");
    expect(visa?.textContent).toContain("Only you answer this");
    const citizen = within(answers).getByText("Are you a US citizen?").closest("li");
    expect(citizen?.textContent).toContain("No · from your profile: you gave this answer yourself");
    expect(citizen?.textContent).not.toContain("Sure");
    const work = within(answers)
      .getByText(/legally authorized/)
      .closest("li");
    expect(work?.textContent).toContain("waits for your “still true”");
    const confirm = within(answers).getByRole("link", {
      name: "Confirm your work status is still true",
    });
    expect(confirm.getAttribute("href")).toBe("/#legal-reconfirm");
    const edit = screen.getByRole("link", { name: "Edit saved answers" });
    expect(edit.getAttribute("href")).toBe("/me#answers-heading");
  });

  it("puts a run you skipped back with Undo, sending the version it loaded", async () => {
    const headers: (string | null)[] = [];
    const skipped = makeRun({
      state: "skipped",
      undoable: true,
      version: 2,
      reason: "Skipped by you.",
    });
    server.use(
      http.post(`/api/v1/autopilot/runs/${RUN.id}/undo-skip`, ({ request }) => {
        headers.push(request.headers.get("If-Match"));
        return HttpResponse.json(makeRun({ version: 3 }));
      }),
    );
    show(skipped);
    fireEvent.click(screen.getByRole("button", { name: /Undo skip/ }));
    expect(await screen.findByText("Back in your list.")).toBeTruthy();
    expect(headers).toEqual(['"2"']);
  });

  it("never offers Undo for a run skipped for your safety", () => {
    show(makeRun({ state: "skipped", undoable: false, reason: "Skipped: possible scam." }));
    expect(screen.queryByRole("button", { name: /Undo skip/ })).toBeNull();
  });

  it("shows a receipt line once you marked it applied, with no undo", () => {
    show(makeRun({ state: "submitted", updated_at: "2026-12-10T15:00:00Z", version: 2 }));
    expect(screen.getByText("You marked this applied on Dec 10, 2026.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Undo/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Review what we prepared" })).toBeNull();
  });

  it("offers a retry when the review cannot load", async () => {
    server.use(http.get(REVIEW_URL, () => HttpResponse.json({}, { status: 500 })));
    show(RUN);
    fireEvent.click(screen.getByRole("button", { name: "Review what we prepared" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("What we prepared could not be loaded.");
    expect(within(alert).getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
