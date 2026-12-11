import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { makeContract, moneyApi } from "../../mocks/money";
import { renderScreens, server } from "../../mocks/test-server";
import Today from "../../routes/today";
import { ContractPage } from "../../mocks/money-pages";

const inDays = (days: number) => new Date(Date.now() + days * 864e5).toISOString().slice(0, 10);

function open(endDate: string | null) {
  const contract = makeContract({ end_date: endDate });
  server.use(...moneyApi([], [contract]).handlers);
  renderScreens(
    { "/money/contracts/:contractId": ContractPage },
    `/money/contracts/${contract.id}`,
  );
}

afterEach(() => localStorage.clear());

describe("Runway", () => {
  it("shows the weeks left and this week's steps, and a step can be ticked", async () => {
    open(inDays(35));
    const box = await screen.findByRole("region", { name: "Runway" });
    expect(
      await within(box).findByText(/35 days left, until .*\. This week: 2 steps\./),
    ).toBeTruthy();
    const step = within(box).getByRole("checkbox", {
      name: "Write to people who helped you before",
    });
    fireEvent.click(step);
    expect((step as HTMLInputElement).checked).toBe(true);
    expect(localStorage.length).toBe(1);
  });

  it("asks for the end date instead of guessing", async () => {
    open(null);
    const box = await screen.findByRole("region", { name: "Runway" });
    expect(await within(box).findByText(/What is the end date of this contract\?/)).toBeTruthy();
    expect(within(box).queryByRole("checkbox")).toBeNull();
  });

  it("says nothing is due this week when the end is far away", async () => {
    open(inDays(120));
    const box = await screen.findByRole("region", { name: "Runway" });
    expect(await within(box).findByText(/Nothing to do this week/)).toBeTruthy();
  });
});

describe("Runway line on Today", () => {
  it("shows one calm line under 8 weeks", async () => {
    const contract = makeContract({ end_date: inDays(49) });
    server.use(...moneyApi([], [contract]).handlers);
    renderScreens({ "/": Today, "/money/contracts/:contractId": ContractPage }, "/");
    expect(await screen.findByText(/Contract ends in 49 days/)).toBeTruthy();
    expect(screen.getByText(/this week: 4 steps/)).toBeTruthy();
    expect(screen.queryByText(/You.re done for today/)).toBeNull();
  });
});
