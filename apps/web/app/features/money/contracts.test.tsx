import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeContract, moneyApi } from "../../mocks/money";
import { renderScreens, server } from "../../mocks/test-server";
import { daysLeftText } from "./contract-columns";
import { ContractPage } from "./contract-page";
import { MoneyPage } from "./money-page";

const bank = makeContract();

function api() {
  const fake = moneyApi([], [bank]);
  server.use(...fake.handlers);
  return fake;
}

function openTab() {
  return renderScreens(
    { "/money": MoneyPage, "/money/contracts/:contractId": ContractPage },
    "/money?tab=contracts",
  );
}

function openContract() {
  return renderScreens(
    { "/money/contracts/:contractId": ContractPage },
    `/money/contracts/${bank.id}`,
  );
}

describe("Contracts", () => {
  it("lists contracts with what is coming up, and opens one", async () => {
    const fake = api();
    fake.reminders.push({
      contract_id: bank.id,
      client: "Example Bank",
      end_date: "2027-07-31",
      due_on: "2027-06-16",
      days_before: 45,
      no_extension: true,
      message:
        "Example Bank ends on 31 Jul 2027, in 45 days. No written extension yet: start applying?",
    });
    openTab();
    const card = await screen.findByRole("article", { name: "Example Bank" });
    expect(within(card).getByText(/31 Jul 2027/)).toBeTruthy();
    expect(await screen.findByText(/No written extension yet/)).toBeTruthy();
    fireEvent.click(within(card).getByRole("link", { name: "Open Example Bank" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Example Bank" })).toBeTruthy();
  });

  it("marks contract terms and counts them, never as legal advice", async () => {
    const fake = api();
    openContract();
    const terms = await screen.findByRole("region", { name: "Contract terms" });
    expect(within(terms).getByText(/0 of 11 checked/)).toBeTruthy();
    expect(within(terms).getByText(/not legal advice/i)).toBeTruthy();
    fireEvent.change(within(terms).getByLabelText("pay when paid"), { target: { value: "ask" } });
    expect(await within(terms).findByText(/1 of 11 checked · 1 to ask/)).toBeTruthy();
    expect(fake.terms.get(bank.id)).toEqual({ pay_when_paid: "ask" });
  });

  it("extends a contract with a new end date and rate", async () => {
    api();
    openContract();
    const extend = await screen.findByRole("form", { name: "Extend the contract" });
    fireEvent.change(within(extend).getByLabelText("New end date"), {
      target: { value: "2027-12-31" },
    });
    fireEvent.change(within(extend).getByLabelText("New rate (optional)"), {
      target: { value: "90" },
    });
    fireEvent.click(within(extend).getByRole("button", { name: "Save extension" }));
    expect(await screen.findByText("Extended")).toBeTruthy();
    expect(screen.getByText(/Ends 31 Dec 2027/)).toBeTruthy();
    expect(screen.getByText(/Rate history: \$85\/hr.*, \$90\/hr/)).toBeTruthy();
  });

  it("ends a contract with a reason, and then it cannot be extended", async () => {
    const fake = api();
    openContract();
    const end = await screen.findByRole("form", { name: "End the contract" });
    fireEvent.change(within(end).getByLabelText("How it ended"), {
      target: { value: "cut_early" },
    });
    fireEvent.change(within(end).getByLabelText("Reason (optional)"), {
      target: { value: "Budget cut." },
    });
    fireEvent.click(within(end).getByRole("button", { name: "End the contract" }));
    expect(fake.contracts[0]?.status).toBe("active"); // nothing is sent before the person confirms
    const confirm = within(end).getByRole("group", {
      name: /End the contract with Example Bank/,
    });
    fireEvent.click(within(confirm).getByRole("button", { name: "Yes, end it" }));
    await waitFor(() => expect(fake.contracts[0]?.status).toBe("cut_early"));
    expect(await screen.findByText("Cut early")).toBeTruthy();
    expect(screen.queryByRole("form", { name: "Extend the contract" })).toBeNull();
    expect(screen.getByText(/Planned end 31 Jul 2027/)).toBeTruthy();
  });

  it("asks first even when Enter is pressed in the reason", async () => {
    const fake = api();
    openContract();
    const end = await screen.findByRole("form", { name: "End the contract" });
    fireEvent.change(within(end).getByLabelText("Reason (optional)"), {
      target: { value: "Budget cut." },
    });
    fireEvent.submit(end); // what Enter in the only text field does
    expect(await within(end).findByRole("button", { name: "Yes, end it" })).toBeTruthy();
    expect(fake.contracts[0]?.status).toBe("active");
  });

  it("moves focus to the question and back", async () => {
    api();
    openContract();
    const end = await screen.findByRole("form", { name: "End the contract" });
    fireEvent.click(within(end).getByRole("button", { name: "End the contract" }));
    const yes = within(end).getByRole("button", { name: "Yes, end it" });
    await waitFor(() => expect(document.activeElement).toBe(yes));
    fireEvent.click(within(end).getByRole("button", { name: "Keep it open" }));
    const again = within(end).getByRole("button", { name: "End the contract" });
    await waitFor(() => expect(document.activeElement).toBe(again));
  });

  it("can keep a contract open after asking to end it", async () => {
    const fake = api();
    openContract();
    const end = await screen.findByRole("form", { name: "End the contract" });
    fireEvent.click(within(end).getByRole("button", { name: "End the contract" }));
    fireEvent.click(within(end).getByRole("button", { name: "Keep it open" }));
    expect(within(end).queryByRole("button", { name: "Yes, end it" })).toBeNull();
    expect(fake.contracts[0]?.status).toBe("active");
  });

  it("shows the server's reason when an extension is refused", async () => {
    api();
    server.use(
      http.post("/api/v1/contracts/:id/extensions", () =>
        HttpResponse.json(
          {
            error: {
              code: "validation_failed",
              message: "x",
              details: { fields: [{ loc: ["body", "end_date"], msg: "This contract has ended." }] },
              request_id: "r",
            },
          },
          { status: 422 },
        ),
      ),
    );
    openContract();
    const extend = await screen.findByRole("form", { name: "Extend the contract" });
    fireEvent.change(within(extend).getByLabelText("New end date"), {
      target: { value: "2027-12-31" },
    });
    fireEvent.click(within(extend).getByRole("button", { name: "Save extension" }));
    expect(await within(extend).findByRole("alert")).toHaveProperty(
      "textContent",
      "This contract has ended.",
    );
  });

  it("says when there are no contracts, and when they cannot be loaded", async () => {
    server.use(...moneyApi().handlers);
    const first = openTab();
    expect(await screen.findByText(/No contracts yet/)).toBeTruthy();
    first.unmount();
    server.use(http.get("/api/v1/contracts", () => HttpResponse.json({}, { status: 500 })));
    openTab();
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("sends the contract's version, and explains a change made elsewhere", async () => {
    const fake = api();
    openContract();
    const terms = await screen.findByRole("region", { name: "Contract terms" });
    fireEvent.change(within(terms).getByLabelText("renewal"), { target: { value: "ask" } });
    expect(await within(terms).findByText(/1 of 11 checked/)).toBeTruthy();
    const contract = fake.contracts[0];
    if (!contract) throw new Error("no contract");
    expect(contract.version).toBe(2); // the terms change sent version 1 and moved it on

    contract.version = 9; // someone changed it in another tab
    const extend = screen.getByRole("form", { name: "Extend the contract" });
    fireEvent.change(within(extend).getByLabelText("New end date"), {
      target: { value: "2027-12-31" },
    });
    fireEvent.click(within(extend).getByRole("button", { name: "Save extension" }));
    expect(await within(extend).findByRole("alert")).toHaveProperty(
      "textContent",
      "This changed in another tab or device. The latest is shown now; check it and try again.",
    );
    expect(contract.end_date).toBe("2027-07-31");
  });

  it("waits for one term to save before taking the next change", async () => {
    const fake = api();
    openContract();
    const terms = await screen.findByRole("region", { name: "Contract terms" });
    fireEvent.change(within(terms).getByLabelText("renewal"), { target: { value: "ask" } });
    fireEvent.change(within(terms).getByLabelText("insurance"), { target: { value: "ask" } });
    expect(await within(terms).findByText(/1 of 11 checked/)).toBeTruthy();
    expect(within(terms).queryByRole("alert")).toBeNull();
    expect(fake.terms.get(bank.id)).toEqual({ renewal: "ask" });
  });
});

describe("daysLeftText", () => {
  it("counts whole days and says Over once the end passed or the contract ended", () => {
    const ends = makeContract({ end_date: "2027-03-10" });
    expect(daysLeftText(ends, "2027-03-01")).toBe("9 days");
    expect(daysLeftText(ends, "2027-03-09")).toBe("1 day");
    expect(daysLeftText(ends, "2027-03-10")).toBe("Ends today");
    expect(daysLeftText(ends, "2027-03-11")).toBe("Over");
    expect(daysLeftText(makeContract({ status: "ended" }), "2027-03-01")).toBe("Over");
    expect(daysLeftText(makeContract({ end_date: null }), "2027-03-01")).toBeNull();
  });
});
