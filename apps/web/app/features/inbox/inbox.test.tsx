import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeApplication } from "../../mocks/applications";
import { CONNECTED, makeMail } from "../../mocks/mail";
import { renderScreens, server } from "../../mocks/test-server";
import { InboxPage } from "./inbox-page";

const app = makeApplication({ stage: "applied", version: 4 });
const moveToRejected = {
  id: "s-stage",
  kind: "stage" as const,
  application: app,
  proposed_stage: "rejected" as const,
  interview: null,
};
const addRound = {
  id: "s-round",
  kind: "round" as const,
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
};

function connected(mails = [makeMail({ suggestions: [moveToRejected] })]) {
  const asked: URL[] = [];
  server.use(
    http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
    http.get("/api/v1/mail/messages", ({ request }) => {
      asked.push(new URL(request.url));
      return HttpResponse.json({ items: mails, next_cursor: null });
    }),
  );
  return asked;
}

describe("Inbox", () => {
  it("asks to connect Gmail in Settings when no mailbox is connected", async () => {
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    const link = await screen.findByRole("link", { name: "Go to Settings → Mail" });
    expect(link.getAttribute("href")).toBe("/settings");
  });

  it("asks for all mail without a category, never category=null", async () => {
    const asked = connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    await waitFor(() => expect(asked.length).toBeGreaterThan(0));
    expect(asked[0]?.searchParams.has("category")).toBe(false);
  });

  it("filters by category in the address and moves a stage only when the person says yes", async () => {
    const asked = connected();
    const sent: { url: string; ifMatch: string | null }[] = [];
    server.use(
      http.post("/api/v1/mail/suggestions/:id/confirm", ({ request }) => {
        sent.push({ url: request.url, ifMatch: request.headers.get("If-Match") });
        return HttpResponse.json(makeMail());
      }),
    );
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    const list = await screen.findByRole("list", { name: "Job mail" });
    expect(
      within(list).getByText("Move Senior Data Engineer at Acme Analytics to Not selected?"),
    ).toBeTruthy();
    expect(sent).toHaveLength(0);
    fireEvent.click(within(list).getByRole("button", { name: "Move it" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]?.url).toContain("/api/v1/mail/suggestions/s-stage/confirm");
    expect(sent[0]?.ifMatch).toBe('"4"');

    fireEvent.click(screen.getByRole("button", { name: "Offer (1)" }));
    await waitFor(() =>
      expect(screen.getByLabelText("Address").textContent).toBe("/inbox?category=offer"),
    );
    await waitFor(() => expect(asked.at(-1)?.searchParams.get("category")).toBe("offer"));
  });

  it("shows mail the person sent with who it went to, the last contact, and asks to mark it applied", async () => {
    const saved = makeApplication({ stage: "saved", version: 2 });
    connected([
      makeMail({
        direction: "sent",
        from_address: "arjun@talentbridge.example",
        last_contact_at: "2026-12-09T10:00:00Z",
        category: "unknown",
        reason: "Mail you sent about a job.",
        application: saved,
        suggestions: [
          { ...moveToRejected, id: "s-applied", application: saved, proposed_stage: "applied" },
        ],
      }),
    ]);
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    const yes = await screen.findByRole("button", { name: "Mark applied" });
    expect(screen.getByText(/You wrote about .*\. Mark it Applied\?/)).toBeTruthy();
    const card = yes.closest("ul")!.closest("li")!;
    expect(card.textContent).toMatch(/To arjun@talentbridge\.example/);
    expect(card.textContent).toMatch(/Last contact/);
  });

  it("says no without changing anything else", async () => {
    connected();
    const dismissed: string[] = [];
    server.use(
      http.post("/api/v1/mail/suggestions/:id/dismiss", ({ params }) => {
        dismissed.push(String(params.id));
        return HttpResponse.json(makeMail());
      }),
    );
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    fireEvent.click(await screen.findByRole("button", { name: "No" }));
    await waitFor(() => expect(dismissed).toEqual(["s-stage"]));
  });

  it("adds an interview from a mail on a click, with its link shown as text", async () => {
    connected([makeMail({ category: "interview", application: null, suggestions: [addRound] })]);
    server.use(
      http.post("/api/v1/mail/suggestions/:id/confirm", () =>
        HttpResponse.json({ error: { code: "mail_not_linked", message: "" } }, { status: 409 }),
      ),
    );
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    await screen.findByText(/https:\/\/meet\.example\.com\/abc-defg/);
    expect(screen.queryByRole("link", { name: /meet\.example\.com/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Add to my interviews" }));
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      "Link this mail to an application first.",
    );
  });

  it("warns about ID papers and the sender, and offers no reply draft", async () => {
    connected([
      makeMail({
        category: "info_request",
        document_mention: "passport",
        sender_warnings: [
          "Your answer would go to a different address from the one that sent this mail.",
        ],
      }),
    ]);
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    expect(
      await screen.findByText(
        "Mentions your passport — answer this one yourself; CareerOS will never draft a reply.",
      ),
    ).toBeTruthy();
    expect(screen.getByText(/different address from the one that sent/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /draft|reply/i })).toBeNull();
  });

  it("shows an opened mail as plain text: no HTML and no links from the mail", async () => {
    const mail = makeMail();
    connected([mail]);
    server.use(
      http.get("/api/v1/mail/messages/:id", () =>
        HttpResponse.json({
          ...mail,
          body: 'Hi Ravi,\n<b>Sorry</b> <a href="https://evil.example/x">see this</a>\nhttps://evil.example/y',
        }),
      ),
    );
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    fireEvent.click(await screen.findByRole("link", { name: "Update on your application" }));
    const text = await screen.findByLabelText("Mail text");
    expect(text.textContent).toContain('<a href="https://evil.example/x">see this</a>');
    expect(text.textContent).toContain("https://evil.example/y");
    expect(text.querySelector("a, b")).toBeNull();
    expect(screen.queryByRole("link", { name: /evil|see this/ })).toBeNull();
    expect(screen.getByLabelText("Address").textContent).toBe(`/inbox?mail=${mail.id}`);
  });

  it("says plainly when Gmail cannot give the mail now", async () => {
    const mail = makeMail();
    connected([mail]);
    server.use(
      http.get("/api/v1/mail/messages/:id", () =>
        HttpResponse.json(
          { error: { code: "upstream_unavailable", message: "" } },
          { status: 502 },
        ),
      ),
    );
    renderScreens({ "/inbox": InboxPage }, `/inbox?mail=${mail.id}`);

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Gmail did not answer. Try again in a minute.",
    );
  });
});
