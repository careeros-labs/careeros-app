import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { CONNECTED, makeMail } from "../../mocks/mail";
import { renderScreens, server } from "../../mocks/test-server";
import { InboxPage } from "./inbox-page";

const ASK = { vendor_key: "harbortalent.example", ask: true, answer: null, muted_until: null };

// An opened mail from a vendor; every answer the person gives is recorded.
function opened(mail: ReturnType<typeof makeMail>, mutedCount = 0) {
  const answers: { key: unknown; answer: string }[] = [];
  const asked: URL[] = [];
  server.use(
    http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
    http.get("/api/v1/mail/messages", ({ request }) => {
      asked.push(new URL(request.url));
      return HttpResponse.json({ items: [mail], next_cursor: null, muted_count: mutedCount });
    }),
    http.get("/api/v1/mail/messages/:id", () =>
      HttpResponse.json({ ...mail, body: "Hi Ravi", interview_unclear: null }),
    ),
    http.put("/api/v1/vendors/:key/screen", async ({ params, request }) => {
      const { answer } = (await request.json()) as { answer: string };
      answers.push({ key: params.key, answer });
      return HttpResponse.json({
        vendor_key: params.key,
        answer,
        answered_at: "2026-12-11T10:00:00Z",
        muted_until: null,
        ask_again_at: null,
      });
    }),
  );
  renderScreens({ "/inbox": InboxPage }, `/inbox?mail=${mail.id}`);
  return { answers, asked };
}

describe("Screener card", () => {
  it("asks about an unknown vendor and sends the answer", async () => {
    const { answers } = opened(makeMail({ screener: ASK }));

    expect((await screen.findByText(/Work with/)).textContent).toContain("harbortalent.example");
    fireEvent.click(screen.getByRole("button", { name: "No" }));

    await waitFor(() => expect(answers).toEqual([{ key: "harbortalent.example", answer: "no" }]));
  });

  it("shows nothing for a vendor you know, or on mail with a sender warning", async () => {
    opened(makeMail({ screener: { ...ASK, ask: false }, subject: "Known one" }));
    await screen.findByRole("heading", { name: "Known one" });
    expect(screen.queryByLabelText("Work with this vendor?")).toBeNull();
  });

  it("hides the card on scam-risk mail", async () => {
    opened(makeMail({ screener: ASK, sender_warnings: ["Reply-To differs from the sender"] }));
    await screen.findAllByText(/Check the sender/);
    expect(screen.queryByLabelText("Work with this vendor?")).toBeNull();
  });

  it("reopens with the current answer so the person can change it", async () => {
    opened(
      makeMail({
        screener: { ...ASK, ask: false, answer: "no", muted_until: "2027-03-11T10:00:00Z" },
      }),
    );
    expect((await screen.findByText(/You said/)).textContent).toContain("You said no");
    expect(screen.getByRole("button", { name: "No" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "Yes" }).getAttribute("aria-pressed")).toBe("false");
  });

  it("shows a muted toggle that asks the list for the muted mail", async () => {
    const { asked } = opened(makeMail(), 3);

    fireEvent.click(await screen.findByRole("button", { name: "3 muted" }));

    await waitFor(() =>
      expect(asked.some((u) => u.searchParams.get("include_muted") === "true")).toBe(true),
    );
    await screen.findByRole("button", { name: "Hide muted" });
  });
});
