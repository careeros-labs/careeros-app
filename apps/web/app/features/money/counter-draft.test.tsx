import type { CounterDraftOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { CounterDraft } from "./counter-draft";

// A fictional offer's draft for the tests only.
function draft(ask: string): CounterDraftOut {
  return {
    ask,
    tax_term: "c2c",
    period: "hour",
    floor: "90.00",
    floor_worked_out: false,
    reasons: ["Rewrote the nightly Spark joins."],
    text: `Hello,\n\nFor this role I am asking for $${ask}/hr C2C.\n\nThank you,`,
    walk_away: "Private: your lowest is $90/hr C2C. Keep this number to yourself.",
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("Counter-offer draft (CO-OFR-06)", () => {
  it("loads only when opened, asks again with the person's number, and copies the text", async () => {
    const asked: (string | null)[] = [];
    server.use(
      http.get("/api/v1/offers/:id/counter-draft", ({ request }) => {
        const ask = new URL(request.url).searchParams.get("ask");
        asked.push(ask);
        return HttpResponse.json(draft(ask ?? "90"));
      }),
    );
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderScreens(
      { "/": () => <CounterDraft offerId="0193b0a0-0000-7000-8000-0000000000a1" offerRate="80" /> },
      "/",
    );
    expect(asked).toEqual([]);

    const summary = screen.getByText("Draft a counter-offer");
    (summary.parentElement as HTMLDetailsElement).open = true;
    fireEvent(summary.parentElement!, new Event("toggle"));
    const box = await screen.findByRole("region", { name: "Counter-offer draft" });
    expect(box.textContent).toContain("$90/hr C2C");
    expect(screen.getByText(/Only you see this: Private: your lowest is \$90/)).toBeTruthy();
    expect(box.textContent).not.toContain("lowest");

    fireEvent.change(screen.getByLabelText("Ask for (USD)"), { target: { value: "75" } });
    fireEvent.click(screen.getByRole("button", { name: "Redo the draft" }));
    expect(screen.getByRole("alert").textContent).toBe(
      "A counter-offer asks for more than the offer. Type a higher number.",
    );
    fireEvent.change(screen.getByLabelText("Ask for (USD)"), { target: { value: "120" } });
    fireEvent.click(screen.getByRole("button", { name: "Redo the draft" }));
    await waitFor(() => expect(box.textContent).toContain("$120/hr C2C"));
    expect(asked).toEqual([null, "120"]);

    fireEvent.click(screen.getByRole("button", { name: "Copy draft" }));
    expect(await screen.findByText(/Copied\. Paste it into your reply/)).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(draft("120").text);
  });
});
