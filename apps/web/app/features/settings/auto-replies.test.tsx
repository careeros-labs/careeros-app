import type { MailPauseIn, MailStatusOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";

import { CONNECTED } from "../../mocks/mail";
import { renderScreens, server } from "../../mocks/test-server";
import Settings from "../../routes/settings";

const FOUNDER: MailStatusOut = {
  ...CONNECTED,
  auto_replies: { allowed: true, send_granted: true, types: [], hold_minutes: 10 },
};
const REVIEW = "“Thank you, I will review it and get back to you soon.”";
const DETAILS = "“Could you please send the full job description and the rate?”";
const NO = "“Thank you, I am not interested in this role at this time.”";

function open(status: MailStatusOut, path = "/settings") {
  let current = status;
  const sent: MailPauseIn[] = [];
  server.use(
    http.get("/api/v1/mail/status", () => HttpResponse.json(current)),
    http.patch("/api/v1/mail", async ({ request }) => {
      const body = (await request.json()) as MailPauseIn;
      sent.push(body);
      const types = body.auto_reply_types ?? current.auto_replies.types;
      current = { ...current, auto_replies: { ...current.auto_replies, types } };
      return HttpResponse.json(current);
    }),
  );
  renderScreens({ "/settings": Settings, "/sign-in": () => <h1>Sign in</h1> }, path);
  return sent;
}

async function replies() {
  const mail = await screen.findByRole("region", { name: "Mail" });
  return within(mail).findByRole("group", { name: "Automatic simple replies (founders only)" });
}

describe("Automatic simple replies", () => {
  it("is not shown to someone off the founders list", async () => {
    open(CONNECTED);
    const mail = await screen.findByRole("region", { name: "Mail" });
    await within(mail).findByRole("button", { name: "Disconnect Gmail" });
    expect(within(mail).queryByRole("group", { name: /Automatic simple replies/ })).toBeNull();
  });

  it("says CareerOS sends nothing unless automatic replies are turned on", async () => {
    open(FOUNDER);
    const mail = await screen.findByRole("region", { name: "Mail" });
    expect(mail.textContent).toContain(
      "It sends nothing unless you turn on automatic replies below (open only to the founders for now).",
    );
  });

  it("turns reply types on one by one, all off at first, with the warnings in plain words", async () => {
    const sent = open(FOUNDER);
    const group = await replies();
    expect(group.textContent).toMatch(/waits 10 minutes first/);
    expect(group.textContent).toMatch(/names ID, tax or bank papers/);
    expect(group.textContent).toMatch(/At most 30 a day/);
    for (const name of [REVIEW, DETAILS, NO]) {
      expect(within(group).getByRole<HTMLInputElement>("checkbox", { name }).checked).toBe(false);
    }

    fireEvent.click(within(group).getByRole("checkbox", { name: REVIEW }));
    await waitFor(() => expect(sent).toEqual([{ auto_reply_types: ["will_review"] }]));
    await waitFor(() =>
      expect(within(group).getByRole<HTMLInputElement>("checkbox", { name: REVIEW }).checked).toBe(
        true,
      ),
    );
    fireEvent.click(within(group).getByRole("checkbox", { name: NO }));
    await waitFor(() => expect(sent[1]).toEqual({ auto_reply_types: ["not_interested"] }));
  });

  it("asks Google for the send permission when it is missing", async () => {
    const google = "https://accounts.google.com/o/oauth2/v2/auth?scope=gmail.send";
    const asked: string[] = [];
    open({ ...FOUNDER, auto_replies: { ...FOUNDER.auto_replies, send_granted: false } });
    server.use(
      http.patch("/api/v1/mail", () =>
        HttpResponse.json({ error: { code: "mail_scope_missing", message: "" } }, { status: 409 }),
      ),
      http.post("/api/v1/mail/connect/google", ({ request }) => {
        asked.push(new URL(request.url).search);
        return HttpResponse.json({ authorization_url: google });
      }),
    );
    const assign = vi.spyOn(window.location, "assign").mockImplementation(() => {});
    const group = await replies();
    expect(group.textContent).toMatch(/asks Google for permission to send/);

    fireEvent.click(within(group).getByRole("checkbox", { name: DETAILS }));

    await vi.waitFor(() => expect(assign).toHaveBeenCalledWith(google));
    expect(asked).toEqual(["?auto_replies=true"]);
    assign.mockRestore();
  });

  it("asks for a fresh sign-in to turn a reply on when the last one is too old", async () => {
    let signedOut = false;
    open(FOUNDER);
    server.use(
      http.patch("/api/v1/mail", () =>
        HttpResponse.json({ error: { code: "reauth_required", message: "" } }, { status: 403 }),
      ),
      http.post("/auth/logout", () => {
        signedOut = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const group = await replies();

    fireEvent.click(within(group).getByRole("checkbox", { name: REVIEW }));

    const alert = await within(group).findByRole("alert");
    expect(alert.textContent).toMatch(/turning on an automatic reply needs a fresh sign-in/);
    expect(group.textContent).not.toMatch(/Could not change this/);
    fireEvent.click(within(alert).getByRole("button", { name: "Sign in again" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeTruthy();
    await waitFor(() => expect(signedOut).toBe(true));
  });

  it("says whether Google gave the send permission", async () => {
    open(FOUNDER, "/settings?mail_error=send_not_granted");
    const mail = await screen.findByRole("region", { name: "Mail" });
    expect(within(mail).getByRole("alert").textContent).toMatch(/did not allow CareerOS to send/);
  });
});
