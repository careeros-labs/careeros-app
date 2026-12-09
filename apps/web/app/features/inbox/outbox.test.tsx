import type { MailOutboxOut, MailStatusOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { CONNECTED } from "../../mocks/mail";
import { renderScreens, server } from "../../mocks/test-server";
import { InboxPage } from "./inbox-page";

const FOUNDER: MailStatusOut = {
  ...CONNECTED,
  auto_replies: { allowed: true, send_granted: true, types: ["will_review"], hold_minutes: 10 },
};

const TOLD =
  "We replied to arjun@talentbridge.example about the Java Developer role. What we said: Thank you for your email about this role. I will review it and get back to you soon.";

function reply(overrides: Partial<MailOutboxOut> = {}): MailOutboxOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000a1",
    mail_id: "0193b0a0-0000-7000-8000-0000000000b1",
    reply_type: "will_review",
    status: "held",
    reason: null,
    reason_text: null,
    to_address: "arjun@talentbridge.example",
    subject: "Java Developer | Remote | C2C",
    text: "Hello,\n\nThank you for your email about this role. I will review it and get back to you soon.\n\nBest regards,\nRavi",
    created_at: new Date(Date.now() - 2 * 60_000).toISOString(),
    send_after: new Date(Date.now() + 8 * 60_000 - 1000).toISOString(),
    decided_at: null,
    sent_at: null,
    notice: null,
    ...overrides,
  };
}

function inbox(status: MailStatusOut, items: MailOutboxOut[]) {
  const asked: string[] = [];
  const undone: string[] = [];
  let current = items;
  server.use(
    http.get("/api/v1/mail/status", () => HttpResponse.json(status)),
    http.get("/api/v1/mail/messages", () => HttpResponse.json({ items: [], next_cursor: null })),
    http.get("/api/v1/mail/outbox", ({ request }) => {
      asked.push(request.url);
      return HttpResponse.json({ items: current, next_cursor: null });
    }),
    http.post("/api/v1/mail/outbox/:id/undo", ({ params }) => {
      undone.push(String(params.id));
      current = current.map((r) => (r.id === params.id ? { ...r, status: "undone" as const } : r));
      return HttpResponse.json(current[0]);
    }),
  );
  renderScreens({ "/inbox": InboxPage }, "/inbox");
  return { asked, undone };
}

describe("Outbox", () => {
  it("shows a held reply with its countdown, and Undo stops it", async () => {
    const { undone } = inbox(FOUNDER, [reply()]);
    const outbox = await screen.findByRole("region", { name: "Outbox" });
    const list = await within(outbox).findByRole("list", { name: "Automatic replies" });
    expect(list.textContent).toMatch(/To arjun@talentbridge\.example/);
    expect(list.textContent).toMatch(/I will review it/);
    expect(list.textContent).toMatch(/Sends in 8 min unless you undo it\./);

    fireEvent.click(within(list).getByRole("button", { name: "Undo" }));

    await waitFor(() => expect(undone).toEqual(["0193b0a0-0000-7000-8000-0000000000a1"]));
    expect(await within(list).findByText("You undid it; it was never sent.")).toBeTruthy();
    expect(within(list).queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("says why a reply was not sent, and offers no Undo once it was sent", async () => {
    const refused = reply({
      id: "0193b0a0-0000-7000-8000-0000000000a2",
      status: "refused",
      reason: "reply_rules",
      reason_text: "The reply rules said no. Answer it yourself.",
      text: null,
      decided_at: new Date().toISOString(),
    });
    const sent = reply({
      status: "sent",
      sent_at: new Date(Date.now() - 5 * 60_000).toISOString(),
      decided_at: new Date().toISOString(),
      notice: TOLD,
    });
    inbox(FOUNDER, [refused, sent]);
    const list = await screen.findByRole("list", { name: "Automatic replies" });
    expect(list.textContent).toMatch(/Not sent: The reply rules said no\. Answer it yourself\./);
    expect(list.textContent).toMatch(/Sent 5 min ago\./);
    expect(within(list).getByText(TOLD)).toBeTruthy();
    expect(list.textContent).not.toMatch(/Best regards/); // the notice, not the whole reply again
    expect(within(list).queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("shows a reply stuck while sending as maybe sent, with no Undo", async () => {
    const stuck = reply({
      status: "sending",
      reason_text: "May have been sent — check Gmail.",
      decided_at: new Date(Date.now() - 11 * 60_000).toISOString(),
    });
    inbox(FOUNDER, [stuck]);
    const list = await screen.findByRole("list", { name: "Automatic replies" });
    expect(list.textContent).toMatch(/May have been sent — check Gmail\./);
    expect(list.textContent).not.toMatch(/Sending now/);
    expect(within(list).queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("is not shown, nor asked for, off the founders list", async () => {
    const { asked } = inbox(CONNECTED, [reply()]);
    await screen.findByText("No job mail yet. New mail is read every few minutes.");
    expect(screen.queryByRole("region", { name: "Outbox" })).toBeNull();
    expect(asked).toEqual([]);
  });
});
