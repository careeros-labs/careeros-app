import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CONNECTED, makeMail } from "../../mocks/mail";
import { renderScreens, server } from "../../mocks/test-server";
import { InboxPage } from "./inbox-page";

const vendor = makeMail({
  category: "recruiter_outreach",
  kind: "vendor_requirement",
  subject: "Java Developer - Austin, TX - C2C",
  application: null,
});
const FULL = {
  subject: "Re: Java Developer - Austin, TX",
  text: "Hi Arjun,\nFit: Java (Wrote Java services); {fit_2}; {fit_3}.\nRate: $65/hr on C2C.\nAvailable: {date}.",
  placeholders: ["fit_2", "fit_3", "date"],
  sources: [
    { line: "Rate: $65/hr on C2C.", source: "Your rate floor (Profile)", quote: "Tax term: C2C" },
  ],
  gaps: ["Kafka"],
};

function opened(full: typeof FULL | null = FULL) {
  server.use(
    http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
    http.get("/api/v1/mail/messages", () =>
      HttpResponse.json({ items: [vendor], next_cursor: null }),
    ),
    http.get("/api/v1/mail/messages/:id", () => HttpResponse.json({ ...vendor, body: "Hi" })),
    http.post("/api/v1/mail/messages/:id/draft", () =>
      HttpResponse.json({ text: "x", used: [], hints: [], rtr_holders: [], full }),
    ),
  );
  renderScreens({ "/inbox": InboxPage }, `/inbox?mail=${vendor.id}`);
}

afterEach(() => vi.restoreAllMocks());

describe("Full reply draft", () => {
  it("is closed until opened, then shows the draft, its sources and the skill gap", async () => {
    opened();
    const button = await screen.findByRole("button", { name: "Reply draft" });
    expect(screen.queryByText("Draft · not sent")).toBeNull();

    fireEvent.click(button);
    expect(await screen.findByText("Draft · not sent")).toBeTruthy();
    expect(screen.getByText(/Subject:/).textContent).toContain("Re: Java Developer - Austin, TX");
    const where = screen.getByText("Where each line comes from").parentElement as HTMLElement;
    expect(within(where).getByText(/Your rate floor \(Profile\)/)).toBeTruthy();
    expect(within(where).getByText("Tax term: C2C")).toBeTruthy();
    expect(screen.getByText(/no confirmed story for it/).textContent).toContain("Kafka");
  });

  it("blocks Copy while a placeholder is empty, and copies once all are filled", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    opened();
    fireEvent.click(await screen.findByRole("button", { name: "Reply draft" }));
    const copy = await screen.findByRole("button", { name: "Copy" });

    expect(copy.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(copy);
    expect(writeText).not.toHaveBeenCalled();
    expect(document.querySelectorAll("mark")).toHaveLength(3);

    for (const [label, value] of [
      ["fit 2", "Spark (Tuned jobs)"],
      ["fit 3", "SQL (Wrote reports)"],
      ["date", "4 January 2027"],
    ] as const) {
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
    }
    expect(document.querySelectorAll("mark")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));

    await waitFor(() => expect(writeText).toHaveBeenCalledOnce());
    const sent = writeText.mock.calls[0]?.[0] ?? "";
    expect(sent).toContain("Subject: Re: Java Developer - Austin, TX");
    expect(sent).toContain("Available: 4 January 2027.");
    expect(sent).not.toContain("{");
  });

  it("says so when the mail holds no requirement", async () => {
    opened(null);
    fireEvent.click(await screen.findByRole("button", { name: "Reply draft" }));
    expect(await screen.findByText(/holds no requirement/)).toBeTruthy();
  });
});
