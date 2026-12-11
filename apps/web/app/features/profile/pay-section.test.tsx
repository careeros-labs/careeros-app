import { fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeContract, moneyApi } from "../../mocks/money";
import { renderScreens, server } from "../../mocks/test-server";
import { PaySection } from "./pay-section";

describe("Pay on Me", () => {
  it("shows the rate lens, and keeps runway and the submit card folded until opened", async () => {
    server.use(
      ...moneyApi([], [makeContract({ end_date: null })]).handlers,
      http.get("/api/v1/profiles", () => HttpResponse.json({ items: [] })),
    );
    renderScreens({ "/me": PaySection }, "/me");
    expect(await screen.findByRole("heading", { name: "Pay" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Your pay floors, three ways" })).toBeTruthy();
    const runway = screen.getByText("Contract runway (private)").closest("details");
    expect(runway?.open).toBe(false);
    fireEvent.click(screen.getByText("Contract runway (private)"));
    expect(runway?.open).toBe(true);
    const card = screen.getByText("Submit card for vendors").closest("details");
    expect(card?.open).toBe(false);
  });
});
