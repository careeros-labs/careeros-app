import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { makeToday } from "../../mocks/today";
import { LegalReconfirm } from "./legal-reconfirm";

function todayIs(items: string[] | null, status = 200) {
  let waiting = items;
  const confirmed: number[] = [];
  server.use(
    http.get("/api/v1/today", () =>
      HttpResponse.json(makeToday({ legal_reconfirm: waiting ? { items: waiting } : null })),
    ),
    http.post("/api/v1/me/legal/confirm", () => {
      confirmed.push(status);
      if (status >= 300) {
        return HttpResponse.json({ error: { code: "x", message: "" } }, { status });
      }
      waiting = null;
      return HttpResponse.json({ items: [] });
    }),
  );
  return confirmed;
}

describe("Re-confirming the legal answers on Today (CO-ANS-09)", () => {
  it("lists what waits, and one tap of Still true puts it back to use", async () => {
    const confirmed = todayIs(["Your work status", "Are you a US citizen?"]);
    renderScreens({ "/": LegalReconfirm }, "/");

    const block = await screen.findByRole("region", { name: "Are these still true?" });
    expect(block.textContent).toContain("Your work status");
    expect(block.textContent).toContain("Are you a US citizen?");
    expect(
      screen.getByRole("link", { name: "Change them in your profile" }).getAttribute("href"),
    ).toBe("/me");

    fireEvent.click(screen.getByRole("button", { name: "Still true" }));
    await waitFor(() => expect(confirmed).toEqual([200]));
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Are these still true?" })).toBeNull(),
    );
  });

  it("shows nothing when every legal answer is fresh", async () => {
    todayIs(null);
    renderScreens({ "/": LegalReconfirm }, "/");
    await waitFor(() => expect(screen.queryByText("Still true")).toBeNull());
  });

  it("says so when the tap could not be saved", async () => {
    todayIs(["Your work status"], 500);
    renderScreens({ "/": LegalReconfirm }, "/");
    fireEvent.click(await screen.findByRole("button", { name: "Still true" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Could not save. Try again.");
  });
});
