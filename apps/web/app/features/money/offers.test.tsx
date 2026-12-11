import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeContract, makeOffer, moneyApi } from "../../mocks/money";
import { makeSavedSearch } from "../../mocks/saved-searches";
import { renderScreens, server } from "../../mocks/test-server";
import { OfferPanel } from "../applications/money-tabs";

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

/** One saved search that sends alerts (with Fast lane); records each change to it. */
function loudSearch() {
  let search = makeSavedSearch({ id: "s1", notify: true, fast_lane: true });
  const patched: unknown[] = [];
  server.use(
    http.get("/api/v1/saved-searches", () => HttpResponse.json([search])),
    http.patch("/api/v1/saved-searches/s1", async ({ request }) => {
      const body = (await request.json()) as Record<string, boolean>;
      patched.push(body);
      search = { ...search, ...body };
      return HttpResponse.json(search);
    }),
  );
  return patched;
}

function open(path = "/money") {
  return renderScreens({ "/money": OfferPanel }, path);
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
    expect((within(form).getByLabelText("Length in months") as HTMLInputElement).type).toBe(
      "number",
    );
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
    expect(table.nextElementSibling?.textContent).toMatch(/not tax advice/i);
  });

  it("opens Take now or wait with the 2 compared offers filled in", async () => {
    api();
    open();
    fireEvent.click(await screen.findByRole("checkbox", { name: "Compare Example Bank" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Compare Example Shop" }));
    fireEvent.click(screen.getByRole("button", { name: "Compare 2 offers" }));

    fireEvent.click(await screen.findByRole("button", { name: "Take these 2 now or wait?" }));

    const dialog = screen.getByRole("dialog", { name: "Take now or wait?" });
    const a = within(dialog).getByRole("group", { name: "Offer A" });
    const b = within(dialog).getByRole("group", { name: "Offer B" });
    expect(within(a).getByLabelText<HTMLInputElement>("Pay").value).toBe("85.00");
    expect(within(a).getByLabelText<HTMLSelectElement>("Pay type").value).toBe("c2c");
    expect(within(b).getByLabelText<HTMLInputElement>("Pay").value).toBe("95.00");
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

  it("accepts with an Idempotency-Key, keeps it after a reload, and can undo within 30 minutes", async () => {
    const fake = api([bank]);
    const first = open();
    const card = await screen.findByRole("article", { name: "Example Bank" });
    fireEvent.click(within(card).getByRole("button", { name: "Accept" }));
    expect(await within(card).findByRole("status")).toHaveProperty(
      "textContent",
      "Accepted. Contract made.",
    );
    expect(fake.accepted[0]?.key).toMatch(/^[0-9a-f-]{36}$/);
    const undoButton = await within(card).findByRole("button", { name: "Undo" });
    expect(within(card).getByRole("link", { name: "Open the contract" }).getAttribute("href")).toBe(
      `/money/contracts/${fake.contracts[0]?.id}`,
    );
    await waitFor(() => expect(document.activeElement).toBe(undoButton));

    first.unmount();
    open();
    const again = await screen.findByRole("article", { name: "Example Bank" });
    expect(await within(again).findByText("Accepted. Contract made.")).toBeTruthy();
    fireEvent.click(within(again).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(fake.undone).toEqual([bank.id]));
    const acceptButton = await within(again).findByRole("button", { name: "Accept" });
    await waitFor(() => expect(document.activeElement).toBe(acceptButton));
  });

  it("offers to go quiet only right after an Accept, never on a later visit", async () => {
    api([bank]);
    const patched = loudSearch();
    const first = open();
    const card = await screen.findByRole("article", { name: "Example Bank" });
    fireEvent.click(within(card).getByRole("button", { name: "Accept" }));
    expect(await within(card).findByRole("button", { name: "Go quiet" })).toBeTruthy();

    first.unmount();
    open();
    const later = await screen.findByRole("article", { name: "Example Bank" });
    expect(await within(later).findByText("Accepted. Contract made.")).toBeTruthy();
    expect(within(later).queryByRole("button", { name: "Go quiet" })).toBeNull();
    expect(patched).toEqual([]);
  });

  it("keeps the way back to alerts after the Accept is undone", async () => {
    api([bank]);
    const patched = loudSearch();
    open();
    const card = await screen.findByRole("article", { name: "Example Bank" });
    fireEvent.click(within(card).getByRole("button", { name: "Accept" }));
    fireEvent.click(await within(card).findByRole("button", { name: "Go quiet" }));
    await within(card).findByRole("button", { name: "Turn alerts back on" });
    fireEvent.click(within(card).getByRole("button", { name: "Undo" }));
    await within(card).findByRole("button", { name: "Accept" });

    fireEvent.click(within(card).getByRole("button", { name: "Turn alerts back on" }));

    await waitFor(() =>
      expect(patched).toEqual([{ notify: false }, { notify: true, fast_lane: true }]),
    );
  });

  it("shows no Undo once the 30 minutes have passed, and says so if it was too late", async () => {
    const fake = api([bank]);
    fake.contracts.push(makeContract({ offer_id: bank.id, undo_until: null }));
    open();
    const card = await screen.findByRole("article", { name: "Example Bank" });
    expect(await within(card).findByText("Accepted. Contract made.")).toBeTruthy();
    expect(within(card).queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("explains a late Undo in plain words", async () => {
    const fake = api([bank]);
    fake.contracts.push(
      makeContract({ offer_id: bank.id, undo_until: new Date(Date.now() + 60_000).toISOString() }),
    );
    server.use(
      http.post("/api/v1/offers/:id/accept/undo", () =>
        HttpResponse.json(
          { error: { code: "undo_window_passed", message: "x", details: {}, request_id: "r" } },
          { status: 409 },
        ),
      ),
    );
    open();
    const card = await screen.findByRole("article", { name: "Example Bank" });
    fireEvent.click(await within(card).findByRole("button", { name: "Undo" }));
    expect(await within(card).findByRole("alert")).toHaveProperty(
      "textContent",
      "The time to undo has passed.",
    );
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
