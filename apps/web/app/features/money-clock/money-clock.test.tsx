import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { moneyClockApi } from "../../mocks/money-clock";
import { renderScreens, server } from "../../mocks/test-server";
import { MoneyClockLine, MoneyClockSection } from "./money-clock";

function open() {
  fireEvent.click(screen.getByText("Money clock"));
}

describe("Money clock on Me", () => {
  it("is closed until opened, and a range is saved when picked", async () => {
    server.use(...moneyClockApi().handlers);
    renderScreens({ "/me": MoneyClockSection }, "/me");
    const fold = (await screen.findByText("Money clock")).closest("details");
    expect(fold?.open).toBe(false);
    open();
    fireEvent.change(await screen.findByLabelText("How long could your money last?"), {
      target: { value: "3to6" },
    });
    await waitFor(() =>
      expect((screen.getByLabelText(/How long could/) as HTMLSelectElement).value).toBe("3to6"),
    );
    expect(screen.getByText(/Your estimate, only for you/)).toBeTruthy();
  });

  it("takes exact numbers and shows the months", async () => {
    server.use(...moneyClockApi().handlers);
    renderScreens({ "/me": MoneyClockSection }, "/me");
    await screen.findByText("Money clock");
    open();
    fireEvent.click(await screen.findByLabelText("Exact numbers"));
    fireEvent.change(screen.getByLabelText("Savings"), { target: { value: "12000" } });
    fireEvent.change(screen.getByLabelText("Spend each month"), { target: { value: "4000" } });
    fireEvent.click(screen.getByRole("button", { name: "Save numbers" }));
    expect(await screen.findByText(/About 3 months of money/)).toBeTruthy();
  });

  it("off keeps and shows no numbers", async () => {
    server.use(
      ...moneyClockApi({ mode: "exact", savings: 5000, monthly_spend: 2500, runway_months: 2 })
        .handlers,
    );
    renderScreens({ "/me": MoneyClockSection }, "/me");
    await screen.findByText("Money clock");
    open();
    expect(await screen.findByText(/About 2 months/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Off"));
    expect(await screen.findByText(/Nothing is kept or shown/)).toBeTruthy();
    expect(screen.queryByText(/About 2 months/)).toBeNull();
  });
});

describe("Money clock line on Today", () => {
  it("shows only when a deadline mode is offered", async () => {
    server.use(
      ...moneyClockApi({ deadline_offer: true, deadline_reason: "legal", mode: "off" }).handlers,
    );
    const legal = renderScreens({ "/": MoneyClockLine }, "/");
    expect(await screen.findByText(/work-status clock is shorter/)).toBeTruthy();
    expect(screen.queryByText(/money/i)).toBeNull();
    legal.unmount();
    server.use(...moneyClockApi({ deadline_offer: true, deadline_reason: "money" }).handlers);
    const { unmount } = renderScreens({ "/": MoneyClockLine }, "/");
    expect(await screen.findByText(/may run out before a typical search/)).toBeTruthy();
    unmount();
    server.use(...moneyClockApi({ deadline_offer: false }).handlers);
    renderScreens({ "/": MoneyClockLine }, "/");
    await waitFor(() => expect(screen.queryByText(/may run out/)).toBeNull());
  });
});
