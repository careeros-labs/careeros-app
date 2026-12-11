import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CONNECTED, makeMail } from "../../mocks/mail";
import { renderScreens, server } from "../../mocks/test-server";
import { InboxPage } from "./inbox-page";

const outreach = makeMail({
  category: "recruiter_outreach",
  subject: "Data Engineer opportunity",
  application: null,
});
const DRAFT = "Hello,\n\n<b>Thank you</b> for your email about this role.\n\nBest regards,\nRavi";

function opened(mail = outreach, drafted?: (body: unknown) => Response, status = CONNECTED) {
  server.use(
    http.get("/api/v1/mail/status", () => HttpResponse.json(status)),
    http.get("/api/v1/mail/messages", () =>
      HttpResponse.json({ items: [mail], next_cursor: null }),
    ),
    http.get("/api/v1/mail/messages/:id", () => HttpResponse.json({ ...mail, body: "Hi Ravi" })),
    http.post("/api/v1/mail/messages/:id/draft", async ({ request }) =>
      drafted
        ? drafted(await request.json())
        : HttpResponse.json({
            text: DRAFT,
            used: ["your name (your account)"],
            hints: [{ field: "rate", text: "Your C2C floor is $85 an hour" }],
          }),
    ),
  );
  renderScreens({ "/inbox": InboxPage }, `/inbox?mail=${mail.id}`);
}

afterEach(() => vi.restoreAllMocks());

describe("Reply draft", () => {
  it("shows the draft as plain text the person can edit, and copies what they edited", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    opened();

    fireEvent.click(await screen.findByRole("button", { name: "Draft a reply" }));
    const box = await screen.findByRole<HTMLTextAreaElement>("textbox", { name: /Your reply/ });
    // There is no send API: the promise on screen is a draft that is never sent.
    expect(screen.getByText("Draft · not sent")).toBeTruthy();
    expect(box.value).toBe(DRAFT);
    expect(box.querySelector("b")).toBeNull();
    expect(screen.getByText("your name (your account)")).toBeTruthy();
    expect(screen.getByText("Your C2C floor is $85 an hour")).toBeTruthy();
    expect(box.value).not.toContain("$85");
    fireEvent.change(box, { target: { value: `${DRAFT}\nPS: edited` } });
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));

    await waitFor(() => expect(writeText).toHaveBeenCalledWith(`${DRAFT}\nPS: edited`));
    expect(await screen.findByText("Copied. Paste it into your reply in Gmail.")).toBeTruthy();
  });

  it("asks for a polite no when the person is not interested", async () => {
    const sent: unknown[] = [];
    opened(outreach, (body) => {
      sent.push(body);
      return HttpResponse.json({ text: "Hello,\n\nNo, thank you.", used: [], hints: [] });
    });

    fireEvent.click(await screen.findByRole("checkbox", { name: "I am not interested" }));
    fireEvent.click(screen.getByRole("button", { name: "Draft a reply" }));

    await waitFor(() => expect(sent).toEqual([{ interested: false }]));
  });

  it("offers no draft, with the reason, for mail that names an ID paper", async () => {
    opened(makeMail({ ...outreach, document_mention: "passport" }));

    expect(
      await screen.findByText(
        "No reply draft: this mail mentions your passport. Answer it yourself.",
      ),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Draft a reply" })).toBeNull();
  });

  it("offers no draft when the sender needs checking", async () => {
    opened(makeMail({ ...outreach, sender_warnings: ["The sender's address looks odd."] }));

    expect(
      await screen.findByText("No reply draft: check who sent this first, and answer it yourself."),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Draft a reply" })).toBeNull();
  });

  it("shows the plain reason when CareerOS refuses the draft", async () => {
    opened(outreach, () =>
      HttpResponse.json(
        {
          error: {
            code: "draft_not_allowed",
            message: "",
            details: { reason: "It shows a scam sign: asks you to pay a fee." },
          },
        },
        { status: 409 },
      ),
    );

    fireEvent.click(await screen.findByRole("button", { name: "Draft a reply" }));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "No reply draft: It shows a scam sign: asks you to pay a fee.",
    );
    expect(screen.queryByRole("textbox", { name: /Your reply/ })).toBeNull();
  });

  it("saves the edited reply to Gmail Drafts when the person turned that on", async () => {
    const saved: unknown[] = [];
    server.use(
      http.post("/api/v1/mail/messages/:id/draft/gmail", async ({ request }) => {
        saved.push(await request.json());
        return HttpResponse.json({
          draft_id: "r-draft-7",
          open_url: "https://mail.google.com/mail/#drafts",
        });
      }),
    );
    opened(outreach, undefined, { ...CONNECTED, drafts_enabled: true });

    fireEvent.click(await screen.findByRole("button", { name: "Draft a reply" }));
    const box = await screen.findByRole<HTMLTextAreaElement>("textbox", { name: /Your reply/ });
    fireEvent.change(box, { target: { value: `${DRAFT}\nPS: edited` } });
    fireEvent.click(await screen.findByRole("button", { name: "Save to Gmail Drafts" }));

    await waitFor(() => expect(saved).toEqual([{ text: `${DRAFT}\nPS: edited` }]));
    expect(await screen.findByText(/Saved in your Gmail Drafts/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open Gmail drafts" }).getAttribute("href")).toBe(
      "https://mail.google.com/mail/#drafts",
    );
  });

  it("makes one Gmail draft when Save to Gmail Drafts is pressed twice quickly", async () => {
    let calls = 0;
    let answer: () => void = () => {};
    const answered = new Promise<void>((resolve) => {
      answer = resolve;
    });
    server.use(
      http.post("/api/v1/mail/messages/:id/draft/gmail", async () => {
        calls += 1;
        await answered;
        return HttpResponse.json({ draft_id: "r-1", open_url: "https://mail.google.com/mail/" });
      }),
    );
    opened(outreach, undefined, { ...CONNECTED, drafts_enabled: true });

    fireEvent.click(await screen.findByRole("button", { name: "Draft a reply" }));
    const save = await screen.findByRole("button", { name: "Save to Gmail Drafts" });
    fireEvent.click(save);
    fireEvent.click(save);
    answer();

    expect(await screen.findByText(/Saved in your Gmail Drafts/)).toBeTruthy();
    expect(calls).toBe(1);
  });

  it("offers no Save to Gmail Drafts while that is off", async () => {
    opened();

    fireEvent.click(await screen.findByRole("button", { name: "Draft a reply" }));
    await screen.findByRole("textbox", { name: /Your reply/ });
    expect(screen.getByRole("button", { name: "Copy" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save to Gmail Drafts" })).toBeNull();
  });

  it("lists the RTRs already given for a vendor's job before the draft, never in it", async () => {
    opened(outreach, () =>
      HttpResponse.json({
        text: DRAFT,
        used: [],
        hints: [],
        rtr_holders: [
          {
            vendor: "Bright Path IT",
            end_client: "Example Bank",
            signed_at: "2026-12-09T15:00:00Z",
            sure: true,
          },
        ],
      }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Draft a reply" }));

    const note = await screen.findByRole("note", { name: "RTRs you already gave" });
    expect(within(note).getByText("Bright Path IT")).toBeTruthy();
    expect(within(note).getByText(/do not give a second RTR/)).toBeTruthy();
    expect(screen.getByRole("textbox").textContent ?? "").not.toContain("Bright Path IT");
  });
});
