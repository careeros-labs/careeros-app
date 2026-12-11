import type { ActivityFeedOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import Autopilot from "../../routes/autopilot";

const APP = "0193b6a0-0000-7000-8000-000000000001";
const MAIL = "0193b6a0-0000-7000-8000-0000000000aa";
const MOVE = "0193b6a0-0000-7000-8000-0000000000bb";
const DECISION = "0193b6a0-0000-7000-8000-0000000000cc";
const base = { job_title: "Data Engineer", company_name: "Acme Fictional", from_stage: null };
const FEED: ActivityFeedOut = {
  items: [
    {
      ...base,
      kind: "stage_moved",
      at: "2026-12-10T15:00:00Z",
      text: "Moved Data Engineer from Saved to Applied after a mail",
      job_id: "j1",
      application_id: APP,
      event_id: MOVE,
      from_stage: "saved",
      proof: `/inbox?mail=${MAIL}`,
      undo: "undo_move",
    },
    {
      ...base,
      kind: "run_skipped",
      at: "2026-12-10T14:00:00Z",
      text: "Data Engineer: Skipped: possible scam (asks for a fee).",
      job_id: "j2",
      application_id: null,
      event_id: null,
      proof: "/autopilot",
      undo: "cannot_undo",
      decision_id: DECISION,
    },
  ],
};

describe("What CareerOS did", () => {
  it("lists each automatic action with its proof, and undoes a mail's move", async () => {
    const sent: (string | null)[] = [];
    server.use(
      http.get("/api/v1/activity", () => HttpResponse.json(FEED)),
      http.get(`/api/v1/applications/${APP}`, () =>
        HttpResponse.json({ id: APP, stage: "applied", version: 4 }),
      ),
      http.post(`/api/v1/mail/moves/${MOVE}/undo`, ({ request }) => {
        sent.push(request.headers.get("If-Match"));
        return HttpResponse.json({});
      }),
    );
    renderScreens({ "/autopilot": Autopilot }, "/autopilot?tab=activity");

    const list = await screen.findByRole("list", { name: "What CareerOS did" });
    const [moved, skipped] = within(list).getAllByRole("listitem") as [HTMLElement, HTMLElement];
    expect(within(moved).getByRole("link", { name: "Why" }).getAttribute("href")).toBe(
      `/inbox?mail=${MAIL}`,
    );
    expect(skipped.textContent).toContain("possible scam");
    expect(skipped.textContent).toContain("Cannot be undone");

    fireEvent.click(within(moved).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(sent).toEqual(['"4"']));
  });

  it("shows why CareerOS decided, read from the decision log", async () => {
    server.use(
      http.get("/api/v1/activity", () => HttpResponse.json(FEED)),
      http.get(`/api/v1/activity/${DECISION}/why`, () =>
        HttpResponse.json({
          id: DECISION,
          kind: "recommendation",
          subject_type: "autopilot_run",
          subject_id: "run-2",
          rules_version: "fit-4",
          text: "Skipped for your safety: possible scam (asks for a fee). Fit 40 of 100 (low).",
          reasons: ["Pay (does not match): no pay given"],
          at: "2026-12-10T14:00:00Z",
        }),
      ),
    );
    renderScreens({ "/autopilot": Autopilot }, "/autopilot?tab=activity");

    const list = await screen.findByRole("list", { name: "What CareerOS did" });
    const skipped = within(list).getAllByRole("listitem")[1] as HTMLElement;
    const why = within(skipped).getByRole("button", { name: "Why?" });
    expect(why.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(why);
    await waitFor(() =>
      expect(skipped.textContent).toContain("Pay (does not match): no pay given"),
    );
    expect(skipped.textContent).toContain("Fit 40 of 100");
    expect(skipped.textContent).toContain("Rules fit-4");
    expect(why.getAttribute("aria-expanded")).toBe("true");
  });
});
