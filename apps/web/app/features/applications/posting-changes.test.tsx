import type { PostingChangesOut } from "@careeros/api-client";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { PostingChanges } from "./posting-changes";

const APP = "0193b0a0-0000-7000-8000-0000000000f1";

// Fictional postings for the tests only.
const base: PostingChangesOut = {
  has_copy: true,
  applied_at: "2026-12-03T15:00:00Z",
  checked_at: "2026-12-09T08:00:00Z",
  board_unchecked_since: null,
  changes: [],
};

function answer(out: PostingChangesOut) {
  server.use(http.get(`/api/v1/applications/${APP}/posting-changes`, () => HttpResponse.json(out)));
  renderScreens({ "/": () => <PostingChanges applicationId={APP} /> }, "/");
  return screen.findByRole("region", { name: "The posting since you applied" });
}

describe("Posting changes since applying", () => {
  it("leads with a calm line, then quotes the posting before and now with dates", async () => {
    const card = await answer({
      ...base,
      changes: [
        {
          field: "pay",
          before: "$75/hr",
          after: "$70/hr",
          before_quote: "Rate: $75/hr C2C.",
          after_quote: "Rate: $70/hr C2C.",
        },
        {
          field: "workplace",
          before: "hybrid",
          after: null,
          before_quote: "Hybrid, 2 days a week in Dallas, TX.",
          after_quote: null,
        },
      ],
    });
    expect(await within(card).findByText(/^The posting changed since you applied/)).toBeTruthy();
    expect(card.textContent).toContain(
      "The posting changed since you applied: pay $75/hr → $70/hr, place hybrid → not stated, 9 Dec 2026.",
    );
    const [pay, place] = within(card).getAllByRole("listitem");
    if (!pay || !place) throw new Error("two changes expected");
    expect(pay.textContent).toContain("When you applied (3 Dec 2026): “Rate: $75/hr C2C.”");
    expect(pay.textContent).toContain("Now (9 Dec 2026): “Rate: $70/hr C2C.”");
    expect(pay.querySelectorAll("bdi")).toHaveLength(2);
    expect(place.textContent).toContain("Now (9 Dec 2026): not stated");
    expect(card.textContent).not.toMatch(/warning|alert|suspicious|watch out|rejected/i);
  });

  it("says when the posting looks closed, with the last day it was seen open", async () => {
    const card = await answer({
      ...base,
      checked_at: "2026-12-05T20:00:00Z",
      changes: [
        { field: "status", before: "open", after: "closed", before_quote: null, after_quote: null },
      ],
    });
    expect(
      await within(card).findByText(
        "This posting looks closed: last seen open 5 Dec 2026, 2 days after you applied.",
      ),
    ).toBeTruthy();
    expect(card.textContent).not.toContain("The posting changed");
  });

  it("says it does not know when the board could not be read, and never calls it closed", async () => {
    const card = await answer({ ...base, board_unchecked_since: "2026-12-05T09:00:00Z" });
    expect(
      await within(card).findByText(
        "We could not check this board since 5 Dec 2026, so we do not know if the posting is still open.",
      ),
    ).toBeTruthy();
    expect(card.textContent).not.toMatch(/closed|No change to/);
  });

  it("says plainly when nothing changed", async () => {
    const card = await answer(base);
    expect(
      await within(card).findByText(
        "No change to pay, place, tax terms or status since you applied (3 Dec 2026).",
      ),
    ).toBeTruthy();
  });

  it("says there is nothing to compare without a copy from applying", async () => {
    const card = await answer({ ...base, has_copy: false });
    expect(
      await within(card).findByText("No copy from when you applied, so nothing to compare."),
    ).toBeTruthy();
  });
});
