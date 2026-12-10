import type { BenchCardOut, PreferencesOutput, ShareOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";

import { BENCH_CARD, PREFERENCES, PROFILE } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import { MoneyPage } from "./money-page";

function person(preferences: PreferencesOutput = PREFERENCES, card: Partial<BenchCardOut> = {}) {
  const converted: unknown[] = [];
  server.use(
    http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
    http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(preferences)),
    http.get("/api/v1/me/bench-card", () =>
      HttpResponse.json<BenchCardOut>({
        ...BENCH_CARD,
        available_from: "2 weeks after an offer",
        notice: "2 weeks",
        ...card,
      }),
    ),
    http.post("/api/v1/rates/convert", async ({ request }) => {
      converted.push(await request.json());
      return HttpResponse.json({
        from_tax_type: "c2c",
        amount: "80",
        cases: [
          {
            bench_weeks: 0,
            paid_hours: "2080",
            yearly_value: "150000",
            equivalents: [{ tax_type: "w2", amount: "66.40", period: "hour", currency: "USD" }],
          },
        ],
        assumptions: [],
        note: "",
      });
    }),
  );
  return converted;
}

/** The share log (CO-PROF-09): what the card sent to the API, and the "still looking?" state. */
function sharing({ needed = false, items = [] as ShareOut[] } = {}) {
  const sent: { what: string; body: unknown }[] = [];
  let due = needed;
  server.use(
    http.get("/api/v1/me/bench-card/shares", () =>
      HttpResponse.json({ items, still_looking_needed: due }),
    ),
    http.post("/api/v1/me/bench-card/shares", async ({ request }) => {
      sent.push({ what: "share", body: await request.json() });
      return HttpResponse.json(items[0] ?? {}, { status: 201 });
    }),
    http.post("/api/v1/me/bench-card/shares/still-looking", () => {
      sent.push({ what: "still looking", body: null });
      due = false;
      return HttpResponse.json({ items, still_looking_needed: false }, { status: 201 });
    }),
    http.post("/api/v1/me/bench-card/shares/:id/withdraw", ({ params }) => {
      sent.push({ what: `withdraw ${params.id}`, body: null });
      return HttpResponse.json(items[0]);
    }),
  );
  return sent;
}

function forWhom(name: string) {
  fireEvent.change(screen.getByLabelText("Who is this card for? (vendor or recruiter)"), {
    target: { value: name },
  });
}

function open() {
  return renderScreens({ "/money": MoneyPage }, "/money?tab=card");
}

const card = () => screen.getByRole("region", { name: "Your submit card" }).textContent ?? "";

afterEach(() => vi.unstubAllGlobals());

describe("Submit card", () => {
  it("builds the card only from what the person entered", async () => {
    person({
      ...PREFERENCES,
      rate_floors: [
        { tax_term: "c2c", amount: "65", currency: "USD", period: "hour" },
        { tax_term: "w2", amount: "55.50", currency: "USD", period: "hour" },
      ],
    });
    open();

    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    expect(card()).toContain("Data Engineer · 8 years of experience");
    expect(card()).toContain("Austin, TX");
    // The floor is the lowest pay the person accepts: it is never on the card by itself.
    expect(card()).not.toContain("Rate");
    expect(card()).not.toContain("$65");
    expect(card()).toContain("Available: 2 weeks after an offer");
    expect(card()).toContain("Notice: 2 weeks");
    expect(card()).toContain("Top skills: Python, Spark");
    expect(card()).not.toContain("Work status");
    expect(screen.queryByRole("checkbox", { name: /work status/ })).toBeNull();
  });

  it("shows a rate only after the person turns it on, starting from the floor they can raise", async () => {
    person({
      ...PREFERENCES,
      rate_floors: [
        { tax_term: "c2c", amount: "65", currency: "USD", period: "hour" },
        { tax_term: "w2", amount: "55.50", currency: "USD", period: "hour" },
      ],
    });
    open();
    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    const tick = screen.getByRole("checkbox", { name: "Show a rate on this card" });
    expect((tick as HTMLInputElement).checked).toBe(false);
    expect(screen.queryByRole("textbox", { name: /rate/ })).toBeNull();

    fireEvent.click(tick);
    const c2c = screen.getByRole<HTMLInputElement>("textbox", { name: "C2C rate (USD per hour)" });
    expect(c2c.value).toBe("65");
    expect(card()).toContain("Rate: $65/hr C2C · $55.50/hr W2");

    fireEvent.change(c2c, { target: { value: "80" } });
    expect(card()).toContain("Rate: $80/hr C2C · $55.50/hr W2");

    fireEvent.change(c2c, { target: { value: "eighty" } });
    expect(card()).toContain("Rate: $55.50/hr W2");
    expect(screen.getByText("Enter an amount like 85 or 85.50.")).toBeTruthy();
    expect(c2c.getAttribute("aria-invalid")).toBe("true");
  });

  it("shows the work status only after the person turns it on", async () => {
    person(
      { ...PREFERENCES, work_status: "green_card", work_status_consent: true },
      { work_status: "Green card holder (US permanent resident)" },
    );
    open();

    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    expect(card()).not.toContain("Green card holder");
    const box = screen.getByRole("checkbox", { name: "Show my work status on this card" });
    expect((box as HTMLInputElement).checked).toBe(false);

    fireEvent.click(box);

    expect(card()).toContain("Work status: Green card holder");
  });

  it("names the current job only after the person turns it on, and records that choice", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    person(PREFERENCES, {
      current_client: "Client A Bank",
      employer_of_record: "Ravi Tech LLC",
      tax_type: "C2C",
    });
    const sent = sharing();
    open();
    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    // Many consultants must not name their client: off each time, card by card.
    expect(card()).not.toContain("Client A Bank");
    const box = screen.getByRole("checkbox", {
      name: "Show my current job on this card (client, who pays me, tax type)",
    });
    expect((box as HTMLInputElement).checked).toBe(false);

    fireEvent.click(box);
    expect(card()).toContain("Current job: Client A Bank · paid by Ravi Tech LLC · C2C");
    forWhom("Apex Staffing");
    fireEvent.click(screen.getByRole("button", { name: "Copy card" }));

    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]?.body).toMatchObject({ grantee: "Apex Staffing", shows_current_job: true });
  });

  it("offers no current-job line when no confirmed job is current", async () => {
    person();
    open();
    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    expect(screen.queryByRole("checkbox", { name: /current job/ })).toBeNull();
  });

  it("copies exactly the card text and sends nothing", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    person();
    const sent = sharing();
    open();
    await waitFor(() => expect(card()).toContain("Ravi Kumar"));

    fireEvent.click(screen.getByRole("button", { name: "Copy card" }));
    expect(await screen.findByText("Write who this card is for first.")).toBeTruthy();
    expect(sent).toEqual([]);

    forWhom("Apex Staffing");
    fireEvent.click(screen.getByRole("button", { name: "Copy card" }));

    expect(await screen.findByText("Copied. Paste it into your message.")).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(card());
    // The share is recorded first: who, how and exactly the parts on the card.
    expect(sent).toEqual([
      {
        what: "share",
        body: {
          grantee: "Apex Staffing",
          how: "copy",
          fields: ["name", "title", "location", "available", "notice", "skills", "links"],
        },
      },
    ]);
  });

  it("adds highlights, links and place, each of which the person can leave out", async () => {
    person(PREFERENCES, {
      relocate: true,
      highlights: ["Faster loads: Loads finish in 40 minutes."],
    });
    open();
    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    expect(card()).toContain("Austin, TX · Remote preferred · Open to relocation");
    expect(card()).toContain("Highlights:\n- Faster loads: Loads finish in 40 minutes.");
    expect(card()).toContain("LinkedIn: https://www.linkedin.com/in/ravi-example");
    expect(
      screen.getByText(
        "Still to fill (not on the card): your start date (answer bank), a confirmed story for a skill (Evidence).",
      ),
    ).toBeTruthy();

    fireEvent.click(screen.getByRole("checkbox", { name: "Highlights from my case studies" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "My links" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Location and remote" }));
    expect(card()).not.toContain("Highlights");
    expect(card()).not.toContain("LinkedIn");
    expect(card()).not.toContain("Austin");
    expect(card()).toContain("Top skills: Python, Spark");
  });

  it("works out the other rate as a marked estimate, for the amount shown only", async () => {
    const converted = person();
    open();
    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    fireEvent.click(screen.getByRole("checkbox", { name: "Show a rate on this card" }));
    const c2c = screen.getByRole<HTMLInputElement>("textbox", { name: "C2C rate (USD per hour)" });
    fireEvent.change(c2c, { target: { value: "80" } });
    fireEvent.click(screen.getByRole("button", { name: "Add a W2 estimate" }));

    await waitFor(() =>
      expect(card()).toContain("Rate: $80/hr C2C · about $66.40/hr W2 (estimate from my C2C rate)"),
    );
    expect(converted).toEqual([{ amount: "80", from_tax_type: "c2c" }]);
    fireEvent.change(c2c, { target: { value: "90" } });
    expect(card()).toContain("Rate: $90/hr C2C");
    expect(card()).not.toContain("estimate");
  });

  it("saves the card as a .txt file", async () => {
    const made: Blob[] = [];
    const { createObjectURL, revokeObjectURL } = URL;
    URL.createObjectURL = (blob: Blob) => {
      made.push(blob);
      return "blob:card";
    };
    URL.revokeObjectURL = () => {};
    // The test browser cannot follow a download link; the file's text is what matters.
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    onTestFinished(() => {
      URL.createObjectURL = createObjectURL;
      URL.revokeObjectURL = revokeObjectURL;
      click.mockRestore();
    });
    person();
    sharing();
    open();
    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    forWhom("Apex Staffing");
    fireEvent.click(screen.getByRole("button", { name: "Download .txt" }));
    await waitFor(() => expect(made).toHaveLength(1));
    expect(await made[0]!.text()).toBe(card() + "\n");
  });

  it("starts the clipboard write inside the click, with the text once the share is saved", async () => {
    const writes: Promise<Blob>[] = [];
    class FakeItem {
      constructor(readonly items: Record<string, Promise<Blob>>) {
        writes.push(items["text/plain"]!);
      }
    }
    const write = vi.fn<(items: FakeItem[]) => Promise<void>>((items) =>
      Promise.all(items.map((i) => i.items["text/plain"])).then(() => undefined),
    );
    vi.stubGlobal("ClipboardItem", FakeItem);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { write } });
    person();
    const sent = sharing();
    open();
    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    forWhom("Apex Staffing");

    fireEvent.click(screen.getByRole("button", { name: "Copy card" }));

    expect(write).toHaveBeenCalledTimes(1); // in the click itself, before any answer
    expect(await (await writes[0]!).text()).toBe(card());
    expect(sent.map((s) => s.what)).toEqual(["share"]);
    expect(await screen.findByText("Copied. Paste it into your message.")).toBeTruthy();
  });

  it("copies nothing when the share cannot be recorded", async () => {
    type Item = { items: Record<string, Promise<Blob>> };
    const write = vi.fn<(items: Item[]) => Promise<void>>((items) =>
      Promise.all(items.map((i) => i.items["text/plain"])).then(() => undefined),
    );
    vi.stubGlobal(
      "ClipboardItem",
      class {
        constructor(readonly items: Record<string, Promise<Blob>>) {}
      },
    );
    vi.stubGlobal("navigator", { ...navigator, clipboard: { write } });
    person();
    sharing();
    server.use(
      http.post("/api/v1/me/bench-card/shares", () =>
        HttpResponse.json({ error: { code: "x", message: "" } }, { status: 500 }),
      ),
    );
    open();
    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    forWhom("Apex Staffing");

    fireEvent.click(screen.getByRole("button", { name: "Copy card" }));

    expect(await screen.findByText("That did not work. Try again.")).toBeTruthy();
    await expect(write.mock.results[0]!.value).rejects.toBeTruthy();
    expect(screen.queryByText(/Could not copy/)).toBeNull();
    expect(screen.queryByText(/Copied/)).toBeNull();
  });

  it("after 14 quiet days, asks 'still looking?' before the card can be shared", async () => {
    person();
    const sent = sharing({ needed: true });
    open();
    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    forWhom("Apex Staffing");
    const copy = await screen.findByRole("button", { name: "Copy card" });
    await waitFor(() => expect(copy.hasAttribute("disabled")).toBe(true));

    fireEvent.click(screen.getByRole("button", { name: "Yes, I am still looking" }));

    await waitFor(() => expect(copy.hasAttribute("disabled")).toBe(false));
    expect(sent).toEqual([{ what: "still looking", body: null }]);
  });

  it("lists who the card went to, and withdraws one only after a second click", async () => {
    person();
    const share: ShareOut = {
      id: "0193b0a0-0000-7000-8000-0000000000d9",
      grantee: "Apex Staffing",
      how: "copy",
      fields: ["name", "title"],
      shared_at: "2026-12-01T15:00:00Z",
      withdrawn_at: null,
    };
    const sent = sharing({ items: [share] });
    open();
    const shared = await screen.findByRole("region", { name: "Shared with" });
    expect(shared.textContent).toContain("Apex Staffing · Dec 1, 2026 · copied · name, title");
    fireEvent.click(
      within(shared).getByRole("button", { name: "Withdraw the card shared with Apex Staffing" }),
    );
    expect(sent).toEqual([]);
    fireEvent.click(within(shared).getByRole("button", { name: "Yes, withdraw" }));
    await waitFor(() => expect(sent).toEqual([{ what: `withdraw ${share.id}`, body: null }]));
  });

  it("asks for a profile when there is none", async () => {
    server.use(http.get("/api/v1/profiles", () => HttpResponse.json([])));
    open();

    const link = await screen.findByRole("link", { name: "Fill in your profile" });
    expect(link.getAttribute("href")).toBe("/me");
  });
});
