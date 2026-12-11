import { fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeApplication } from "../../mocks/applications";
import { CONNECTED, makeMail } from "../../mocks/mail";
import { renderScreens, server } from "../../mocks/test-server";
import { InboxPage } from "./inbox-page";

const REASON = {
  code: "pay_to_work",
  text: "Asks you to pay a fee to get work.",
  quote: "pay a one-time marketing package of $4,500 https://pay.example/now",
};
const scam = makeMail({
  category: "recruiter_outreach",
  subject: "Data Engineer, start now",
  application: null,
  triage: { verdict: "scam risk", reasons: [REASON], overridden: false },
});
const real = makeMail({
  id: "0193b0a0-0000-7000-8000-0000000000m2",
  category: "recruiter_outreach",
  subject: "Java Developer | C2C",
  application: null,
  triage: {
    verdict: "requirement",
    reasons: [{ code: "good_rate", text: "States a rate.", quote: "$70/hr" }],
    overridden: false,
  },
});

function opened(mail: typeof scam) {
  let current = mail;
  server.use(
    http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
    http.get("/api/v1/mail/messages", () =>
      HttpResponse.json({ items: [current], next_cursor: null }),
    ),
    http.get("/api/v1/mail/messages/:id", () =>
      HttpResponse.json({ ...current, body: "Pay at https://pay.example/now" }),
    ),
    http.put("/api/v1/mail/messages/:id/triage-override", async ({ request }) => {
      const { fine } = (await request.json()) as { fine: boolean };
      current = { ...current, triage: { ...current.triage!, overridden: fine } };
      return HttpResponse.json(current);
    }),
  );
  renderScreens({ "/inbox": InboxPage }, `/inbox?mail=${mail.id}`);
}

describe("Mail verdict", () => {
  it("shows the verdict line and a Why list with each quote", async () => {
    opened(real);
    expect(await screen.findByLabelText("Mail text")).toBeTruthy();
    expect(screen.getAllByText("Looks like a real requirement").length).toBeGreaterThan(0);
    expect(screen.getAllByText("States a rate.").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/\$70\/hr/).length).toBeGreaterThan(0);
    expect(await screen.findByRole("button", { name: "Draft a reply" })).toBeTruthy();
  });

  it("hides Track and Reply on a scam-risk mail and shows its quote as text, not a link", async () => {
    opened(scam);
    expect(await screen.findByLabelText("Mail text")).toBeTruthy();
    expect(screen.getAllByText(/Scam risk/).length).toBeGreaterThan(0);
    expect(screen.queryByRole("link", { name: "Track" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Draft a reply" })).toBeNull();
    expect(screen.queryByRole("link", { name: /pay\.example/ })).toBeNull();
    expect(screen.getAllByText(/marketing package/).length).toBeGreaterThan(0);
  });

  it("brings Track back when the person reports the mail as fine", async () => {
    opened(scam);
    await screen.findByLabelText("Mail text");
    fireEvent.click(await screen.findByRole("button", { name: "Report as fine" }));
    expect(await screen.findByRole("link", { name: "Track" })).toBeTruthy();
    expect(screen.getAllByText(/you said it is fine/).length).toBeGreaterThan(0);
  });

  it("hides the suggestion buttons on a scam-risk mail until it is reported as fine", async () => {
    const application = makeApplication({ id: "app-s", stage: "applied", version: 1 });
    opened({
      ...scam,
      suggestions: [
        { id: "s1", kind: "stage", application, proposed_stage: "rejected", interview: null },
      ],
    });
    await screen.findByLabelText("Mail text");
    expect(screen.queryByRole("list", { name: "Suggestions" })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Report as fine" }));
    expect(await screen.findByRole("list", { name: "Suggestions" })).toBeTruthy();
  });

  it("hides the interview Confirm button on a scam-risk mail until it is reported as fine", async () => {
    opened({
      ...scam,
      application: makeApplication({ id: "app-r", stage: "interview", version: 1 }),
      suggestions: [
        {
          id: "s-round",
          kind: "round",
          application: null,
          proposed_stage: null,
          interview: {
            starts_at: "2027-03-16T15:30:00Z",
            ends_at: "2027-03-16T16:30:00Z",
            time_zone: "America/Chicago",
            title: "Technical interview",
            place: null,
            meeting_link: "https://meet.example.com/abc-defg",
            organizer: "Lee Park",
          },
        },
      ],
    });
    await screen.findByLabelText("Mail text");
    expect(screen.queryByRole("button", { name: "Confirm" })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Report as fine" }));
    expect(await screen.findByRole("button", { name: "Confirm" })).toBeTruthy();
  });
});
