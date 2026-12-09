import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeOffer, moneyApi } from "../../mocks/money";
import { renderScreens, server } from "../../mocks/test-server";
import { MoneyPage } from "./money-page";

const bank = makeOffer({ id: "0193b0a0-0000-7000-8000-0000000000c1", end_client: "Example Bank" });
const shop = makeOffer({
  id: "0193b0a0-0000-7000-8000-0000000000c2",
  end_client: "Example Shop",
  rate_amount: "95.00",
  duration_months: 12,
  pay_when_paid: true,
});

function api(start = [bank, shop]) {
  const fake = moneyApi(start);
  server.use(...fake.handlers);
  return fake;
}

function open(path = "/money") {
  return renderScreens({ "/money": MoneyPage }, path);
}

function fill(scope: HTMLElement, label: string, value: string) {
  fireEvent.change(within(scope).getByLabelText(label), { target: { value } });
}

describe("Offers", () => {
  it("adds an offer and shows it in the list", async () => {
    const fake = api([]);
    open();
    expect(await screen.findByText(/No offers yet/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add an offer" }));
    const form = screen.getByRole("form", { name: "Add an offer" });
    fill(form, "Vendor", "Arjun Staffing");
    fill(form, "End client", "Example Bank");
    fill(form, "Rate", "85");
    fill(form, "Days until an invoice is paid", "45");
    fireEvent.click(within(form).getByRole("button", { name: "Save offer" }));

    expect(await screen.findByRole("article", { name: "Example Bank" })).toBeTruthy();
    expect(fake.offers[0]).toMatchObject({
      vendor_chain: ["Arjun Staffing"],
      end_client: "Example Bank",
      tax_term: "c2c",
      rate_amount: "85.00",
      net_days: 45,
    });
  });

  it("compares chosen offers with their yearly and contract values and warning flags", async () => {
    api();
    open();
    fireEvent.click(await screen.findByRole("checkbox", { name: "Compare Example Bank" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Compare Example Shop" }));
    fireEvent.click(screen.getByRole("button", { name: "Compare 2 offers" }));

    const table = await screen.findByRole("table", { name: "Offers side by side" });
    const shopRow = within(table).getByRole("row", { name: /Example Shop/ });
    expect(within(shopRow).getByText("Pay when paid")).toBeTruthy();
    const bankRow = within(table).getByRole("row", { name: /Example Bank/ });
    expect(within(bankRow).getByText("Below your rate floor")).toBeTruthy();
    expect(within(table).getAllByText(/\$/).length).toBeGreaterThan(0);
    expect(within(table.parentElement as HTMLElement).getByText(/not tax advice/i)).toBeTruthy();
  });

  it("lets at most 4 offers be compared", async () => {
    api(
      [1, 2, 3, 4, 5].map((n) =>
        makeOffer({ id: `0193b0a0-0000-7000-8000-00000000000${n}`, end_client: `Client ${n}` }),
      ),
    );
    open();
    for (const n of [1, 2, 3, 4]) {
      fireEvent.click(await screen.findByRole("checkbox", { name: `Compare Client ${n}` }));
    }
    const fifth = screen.getByRole("checkbox", { name: "Compare Client 5" }) as HTMLInputElement;
    expect(fifth.disabled).toBe(true);
  });

  it("accepts with an Idempotency-Key and can undo within 30 minutes", async () => {
    const fake = api([bank]);
    open();
    const card = await screen.findByRole("article", { name: "Example Bank" });
    fireEvent.click(within(card).getByRole("button", { name: "Accept" }));
    expect(await within(card).findByText(/Contract made/)).toBeTruthy();
    expect(fake.accepted[0]?.key).toMatch(/^[0-9a-f-]{36}$/);
    expect(within(card).getByRole("link", { name: "Open the contract" }).getAttribute("href")).toBe(
      `/money/contracts/${fake.contracts[0]?.id}`,
    );

    fireEvent.click(within(card).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(fake.undone).toEqual([bank.id]));
    expect(await within(card).findByRole("button", { name: "Accept" })).toBeTruthy();
  });

  it("says so when accepting fails", async () => {
    api([bank]);
    server.use(
      http.post("/api/v1/offers/:id/accept", () => HttpResponse.json({}, { status: 500 })),
    );
    open();
    const card = await screen.findByRole("article", { name: "Example Bank" });
    fireEvent.click(within(card).getByRole("button", { name: "Accept" }));
    expect(await within(card).findByRole("alert")).toBeTruthy();
  });
});
