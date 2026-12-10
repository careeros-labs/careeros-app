import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { moneyApi } from "../../mocks/money";
import { PREFERENCES } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import { MoneyPage } from "./money-page";

const PROFILE = {
  id: "0193b0a0-0000-7000-8000-0000000000p1",
  name: "Data roles",
  is_default: true,
};

function withFloors(rate_floors = PREFERENCES.rate_floors) {
  server.use(
    ...moneyApi([]).handlers,
    http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
    http.get("/api/v1/profiles/:id/preferences", () =>
      HttpResponse.json({ ...PREFERENCES, rate_floors }),
    ),
  );
}

const lens = () => screen.findByRole("region", { name: "Your pay floors, three ways" });

describe("Money rate lens (F3.1)", () => {
  it("shows the person's own floor first, exact in its own family", async () => {
    withFloors();
    renderScreens({ "/money": MoneyPage }, "/money");
    const box = await lens();

    const first = await within(box).findByRole("button", { name: "C2C or 1099 per hour" });
    expect(first.getAttribute("aria-pressed")).toBe("true");
    expect(await within(box).findByText("$65/hr")).toBeTruthy();
    expect(within(box).queryByText("estimate")).toBeNull();
    // 44 px targets on a phone.
    for (const chip of within(box).getAllByRole("button", { name: /per hour|Per year/ })) {
      expect(chip.className).toContain("min-h-11");
    }
  });

  it("marks every converted number an estimate and says how it is made", async () => {
    withFloors();
    renderScreens({ "/money": MoneyPage }, "/money");
    const box = await lens();

    fireEvent.click(await within(box).findByRole("button", { name: "W2 per hour" }));
    expect(await within(box).findByText("≈ $52–57/hr")).toBeTruthy();
    expect(within(box).getByText("estimate").getAttribute("data-truth")).toBe("estimate");
    fireEvent.click(within(box).getByRole("button", { name: "Per year" }));
    expect(await within(box).findByText("≈ $108k–118k/yr")).toBeTruthy();
    expect(within(box).getByText(/as a yearly W2 salary/)).toBeTruthy();
    expect(within(box).getByText("How we estimate")).toBeTruthy();
  });

  it("asks for floors instead of inventing a number", async () => {
    withFloors([]);
    renderScreens({ "/money": MoneyPage }, "/money");
    const box = await lens();

    const link = await within(box).findByRole("link", { name: "Add your pay floors" });
    expect(link.getAttribute("href")).toBe("/me");
    expect(box.textContent).not.toMatch(/\$\d/);
  });
});
