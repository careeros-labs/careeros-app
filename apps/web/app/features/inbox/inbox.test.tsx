import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeApplication } from "../../mocks/applications";
import { CONNECTED, makeMail } from "../../mocks/mail";
import { NO_MAILBOX, renderScreens, server } from "../../mocks/test-server";
import { whenText } from "../applications/round-words";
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

// An opened mail: the list item plus its text and, for an interview, the unclear-time reason.
function opened(mail: ReturnType<typeof makeMail>, interviewUnclear: string | null = null) {
  connected([mail]);
  const confirmed: { url: string; ifMatch: string | null }[] = [];
  server.use(
    http.get("/api/v1/mail/messages/:id", () =>
      HttpResponse.json({ ...mail, body: "Hi Ravi", interview_unclear: interviewUnclear }),
    ),
    http.post("/api/v1/mail/suggestions/:id/confirm", ({ request }) => {
      confirmed.push({ url: request.url, ifMatch: request.headers.get("If-Match") });
      return HttpResponse.json({ ...mail, suggestions: [] });
    }),
  );
  renderScreens({ "/inbox": InboxPage }, `/inbox?mail=${mail.id}`);
  return confirmed;
}

const bank = makeApplication({
  id: "0193b0a0-0000-7000-8000-0000000000f2",
  stage: "interview",
  job: { id: "j-bank", title: "Platform Engineer", company_name: "Example Bank", workplace: null },
});

// An opened mail the person can link: every link they pick is recorded and shown on the mail.
function linkable(mail: ReturnType<typeof makeMail>) {
  connected([mail]);
  const linked: (string | null)[] = [];
  let current = mail;
  server.use(
    http.get("/api/v1/applications", () =>
      HttpResponse.json({ items: [app, bank], next_cursor: null }),
    ),
    http.get("/api/v1/mail/messages/:id", () =>
      HttpResponse.json({ ...current, body: "Hi Ravi", interview_unclear: null }),
    ),
    http.patch("/api/v1/mail/messages/:id", async ({ request }) => {
      const { application_id } = (await request.json()) as { application_id: string | null };
      linked.push(application_id);
      current = { ...mail, application: [app, bank].find((a) => a.id === application_id) ?? null };
      return HttpResponse.json(current);
    }),
  );
  renderScreens({ "/inbox": InboxPage }, `/inbox?mail=${mail.id}`);
  return linked;
}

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
  it("shows a move made by mail with an Undo that sends the application's version", async () => {
    const moved = makeMail({
      application: makeApplication({ stage: "rejected", version: 5 }),
      moved: {
        event_id: "e-moved",
        from_stage: "applied",
        to_stage: "rejected",
        at: "2026-12-08T15:06:00Z",
      },
    });
    connected([moved]);
    const undone: { url: string; ifMatch: string | null }[] = [];
    server.use(
      http.post("/api/v1/mail/moves/:id/undo", ({ request }) => {
        undone.push({ url: request.url, ifMatch: request.headers.get("If-Match") });
        return HttpResponse.json({ ...moved, moved: null });
      }),
    );
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    const line = await screen.findByText(/Updated by mail: Applied → Not selected/);
    fireEvent.click(within(line.closest("p")!).getByRole("button", { name: "Undo" }));

    await waitFor(() => expect(undone).toHaveLength(1));
    expect(undone[0]!.url).toMatch(/\/api\/v1\/mail\/moves\/e-moved\/undo$/);
    expect(undone[0]!.ifMatch).toBe('"5"');
  });

  it("says plainly that mail is not open to this person yet, and offers the paste page", async () => {
    server.use(http.get("/api/v1/auth/options", () => HttpResponse.json({ google: true })));
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    expect(await screen.findByText(/open to a few test users for now/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Go to Settings → Mail" })).toBeNull();
    const paste = screen.getByRole("link", { name: "paste a job email" });
    expect(paste.getAttribute("href")).toBe("/jobs/paste");
  });

  it("does not blame a test-user list when the server has no Google sign-in", async () => {
    server.use(http.get("/api/v1/auth/options", () => HttpResponse.json({ google: false })));
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    expect(await screen.findByText(/not set up on this server yet/)).toBeTruthy();
    expect(screen.queryByText(/few test users/)).toBeNull();
  });

  it("gives no reason while the sign-in options have not loaded", async () => {
    server.use(http.get("/api/v1/auth/options", () => HttpResponse.error()));
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    expect(await screen.findByRole("link", { name: "paste a job email" })).toBeTruthy();
    expect(screen.queryByText(/few test users/)).toBeNull();
    expect(screen.queryByText(/not set up on this server/)).toBeNull();
  });

  it("asks to connect Gmail in Settings when no mailbox is connected", async () => {
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({ ...NO_MAILBOX, can_connect: true }),
      ),
    );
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

    const list = await screen.findByRole("region", { name: "Application news" });
    expect(
      within(list).getByText("Move Senior Data Engineer at Acme Analytics to Not selected?"),
    ).toBeTruthy();
    expect(sent).toHaveLength(0);
    fireEvent.click(within(list).getByRole("button", { name: "Move it" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]?.url).toContain("/api/v1/mail/suggestions/s-stage/confirm");
    expect(sent[0]?.ifMatch).toBe('"4"');

    fireEvent.change(screen.getByRole("combobox", { name: "Kind" }), {
      target: { value: "offer" },
    });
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

  it("offers to add an interview from an opened invite and adds it on one click", async () => {
    const hostile = { ...addRound.interview, organizer: "Lee Park <lee@harborline.example>" };
    const confirmed = opened(
      makeMail({ category: "interview", suggestions: [{ ...addRound, interview: hostile }] }),
    );

    const card = await screen.findByRole("region", { name: "Add this interview" });
    // Testing Library turns the thin spaces of a time range into plain spaces.
    const time = `${whenText(addRound.interview)} your time (written in America/Chicago)`;
    expect(within(card).getByText(time.replace(/\s+/g, " "), { exact: false })).toBeTruthy();
    expect(within(card).getByText(/Lee Park <lee@harborline\.example>/)).toBeTruthy();
    expect(within(card).getByText(/https:\/\/meet\.example\.com\/abc-defg/)).toBeTruthy();
    expect(within(card).queryByRole("link")).toBeNull();
    expect(confirmed).toHaveLength(0);
    fireEvent.click(within(card).getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(confirmed).toHaveLength(1));
    expect(confirmed[0]?.url).toContain("/api/v1/mail/suggestions/s-round/confirm");
    expect(confirmed[0]?.ifMatch).toBeNull();
  });

  it("shows why an unclear invite has no time, with no button to add it", async () => {
    opened(
      makeMail({ category: "interview", suggestions: [] }),
      "There is no time zone next to the time, so it could mean any place.",
    );

    const card = await screen.findByRole("region", { name: "Add this interview" });
    expect(within(card).getByText(/no time zone next to the time/)).toBeTruthy();
    expect(within(card).queryByRole("button")).toBeNull();
  });

  it("asks to link an invite to an application before it can be added", async () => {
    const maybe = {
      id: "s-link",
      kind: "link" as const,
      application: app,
      proposed_stage: null,
      interview: null,
    };
    const confirmed = opened(
      makeMail({ category: "interview", application: null, suggestions: [addRound, maybe] }),
    );

    const card = await screen.findByRole("region", { name: "Add this interview" });
    expect(within(card).getByText(/Pick the application this mail is about first/)).toBeTruthy();
    expect(within(card).queryByRole("button", { name: "Confirm" })).toBeNull();
    fireEvent.click(within(card).getByRole("button", { name: "Yes, link it" }));
    await waitFor(() => expect(confirmed).toHaveLength(1));
    expect(confirmed[0]?.url).toContain("/api/v1/mail/suggestions/s-link/confirm");
  });

  it("links an invite that matched no application to one the person finds, then offers Confirm", async () => {
    const linked = linkable(
      makeMail({ category: "interview", application: null, suggestions: [addRound] }),
    );

    const card = await screen.findByRole("region", { name: "Add this interview" });
    const picker = within(card).getByRole("group", { name: "Link to an application" });
    expect(within(card).queryByRole("button", { name: "Confirm" })).toBeNull();
    fireEvent.change(within(picker).getByRole("searchbox", { name: "Find an application" }), {
      target: { value: "example bank" },
    });
    expect(within(picker).queryByRole("button", { name: /Acme Analytics/ })).toBeNull();
    fireEvent.click(
      within(picker).getByRole("button", { name: "Platform Engineer at Example Bank · Interview" }),
    );
    await waitFor(() => expect(linked).toEqual([bank.id]));
    expect(await within(card).findByRole("button", { name: "Confirm" })).toBeTruthy();
    expect(screen.getAllByRole("group", { name: "Link to an application" })).toHaveLength(1);
  });

  it("changes the link of an opened mail, then unlinks it", async () => {
    const linked = linkable(makeMail());

    const group = await screen.findByRole("group", { name: "Link to an application" });
    expect(within(group).getByText(/Senior Data Engineer at Acme Analytics/)).toBeTruthy();
    fireEvent.click(within(group).getByRole("button", { name: "Change" }));
    fireEvent.click(
      await within(group).findByRole("button", {
        name: "Platform Engineer at Example Bank · Interview",
      }),
    );
    await waitFor(() => expect(linked).toEqual([bank.id]));
    expect(await within(group).findByText(/Platform Engineer at Example Bank/)).toBeTruthy();
    fireEvent.click(within(group).getByRole("button", { name: "Unlink" }));
    await waitFor(() => expect(linked).toEqual([bank.id, null]));
    expect(
      await within(group).findByRole("searchbox", { name: "Find an application" }),
    ).toBeTruthy();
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

  it("calmly warns before sending ID copies on a mail that asks for papers, and only there", async () => {
    connected([
      makeMail({ id: "m-papers", category: "info_request", document_mention: "green card copy" }),
      makeMail({ id: "m-other", subject: "Hello", category: "recruiter_outreach" }),
    ]);
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    // In groups on "All": papers are application news, the other a recruiter reply.
    const papers = within(
      await screen.findByRole("region", { name: "Application news" }),
    ).getAllByRole("listitem")[0];
    const other = within(screen.getByRole("region", { name: "Recruiter replies" })).getAllByRole(
      "listitem",
    )[0];
    expect(within(papers!).getByText(/document abuse/).textContent).toBe(
      "Send ID papers, your SSN, date of birth or bank details only after an offer, during onboarding. For the I-9 you choose which document to show; asking for one specific document can be “document abuse” under US law. Your rights (US Justice Department)",
    );
    expect(
      within(papers!)
        .getByRole("link", { name: /rights/ })
        .getAttribute("href"),
    ).toBe(
      "https://www.justice.gov/crt/lawful-permanent-residents-employment-rights-under-immigration-and-nationality-act",
    );
    expect(within(other!).queryByText(/document abuse/)).toBeNull();
  });

  it("shows the same line on a mail that asks for an SSN", async () => {
    connected([makeMail({ category: "info_request", document_mention: "Social Security number" })]);
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    expect(
      await screen.findByText(/your SSN, date of birth or bank details only after an offer/),
    ).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/illegal/i);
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
