import { getExportInvoicesUrl } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeContract, moneyApi } from "../../mocks/money";
import { renderScreens, server } from "../../mocks/test-server";
import { MoneyPage } from "./money-page";

const bank = makeContract();
const daysAgo = (n: number) => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10);

function api() {
  const fake = moneyApi([], [bank]);
  server.use(...fake.handlers);
  return fake;
}

function open() {
  return renderScreens({ "/money": MoneyPage }, "/money?tab=invoices");
}

async function addInvoice(number: string, extra: Record<string, string> = {}) {
  fireEvent.click(await screen.findByRole("button", { name: "Add an invoice" }));
  const form = screen.getByRole("form", { name: "Add an invoice" });
  await within(form).findByRole("option", { name: "Example Bank" }); // the contracts have loaded
  const fill = (label: string, value: string) =>
    fireEvent.change(within(form).getByLabelText(label), { target: { value } });
  fill("Contract", bank.id);
  fill("Invoice number", number);
  fill("Work from", "2027-02-01");
  fill("Work to", "2027-02-28");
  fill("Amount ($)", "13600");
  for (const [label, value] of Object.entries(extra)) fill(label, value);
  fireEvent.click(within(form).getByRole("button", { name: "Save invoice" }));
}

describe("Invoices", () => {
  it("adds an invoice, marks it sent and paid, and totals the month", async () => {
    const fake = api();
    open();
    expect(await screen.findByText(/No invoices yet/)).toBeTruthy();
    await addInvoice("INV-7");
    const card = await screen.findByRole("article", { name: "INV-7 · Example Bank" });
    expect(within(card).getByText("Draft")).toBeTruthy();
    expect(fake.invoices[0]).toMatchObject({ number: "INV-7", amount: "13600.00" });

    fireEvent.click(within(card).getByRole("button", { name: "Mark sent" }));
    expect(await within(card).findByText("Open")).toBeTruthy();
    fireEvent.click(within(card).getByRole("button", { name: "Mark paid" }));
    fireEvent.click(within(card).getByRole("button", { name: "Save payment" }));
    expect(await within(card).findByText("Paid")).toBeTruthy();

    const months = screen.getByRole("table", { name: "Money by month" });
    const feb = within(months).getByRole("row", { name: /Feb 2027/ });
    expect(within(feb).getAllByText("$13,600").length).toBe(2); // invoiced and paid
  });

  it("flags an overdue invoice and shows a reminder draft that is never sent", async () => {
    api();
    open();
    await addInvoice("INV-8", {
      "Sent on (optional)": daysAgo(40),
      "Days until paid (optional)": "30",
    });
    const card = await screen.findByRole("article", { name: "INV-8 · Example Bank" });
    expect(await within(card).findByText("Overdue: 10 days")).toBeTruthy();
    fireEvent.click(within(card).getByRole("button", { name: "Reminder email" }));
    const draft = await within(card).findByRole("textbox", { name: "Reminder email to copy" });
    expect((draft as HTMLTextAreaElement).value).toMatch(/10 days past due/);
    expect(within(card).getByText(/never sends it/)).toBeTruthy();
  });

  it("links the spreadsheet download and explains a repeated number", async () => {
    api();
    open();
    const link = await screen.findByRole("link", { name: "Download invoices (CSV)" });
    expect(link.getAttribute("href")).toBe(getExportInvoicesUrl());
    expect(link.hasAttribute("download")).toBe(true);
    await addInvoice("INV-9");
    await screen.findByRole("article", { name: "INV-9 · Example Bank" });
    await addInvoice("INV-9");
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      "This contract already has an invoice with that number.",
    );
  });

  it("records a short payment, offers its reminder, and can undo", async () => {
    const fake = api();
    open();
    await addInvoice("INV-10", {
      "Sent on (optional)": daysAgo(3),
      "Days until paid (optional)": "30",
    });
    const card = await screen.findByRole("article", { name: "INV-10 · Example Bank" });
    fireEvent.click(within(card).getByRole("button", { name: "Mark paid" }));
    const received = within(card).getByLabelText("Amount received ($)") as HTMLInputElement;
    expect(received.value).toBe("13600.00");
    fireEvent.change(received, { target: { value: "13000" } });
    fireEvent.click(within(card).getByRole("button", { name: "Save payment" }));
    expect(await within(card).findByText("Short paid")).toBeTruthy();
    expect(fake.invoices[0]?.paid_amount).toBe("13000");
    expect(within(card).getByRole("button", { name: "Reminder email" })).toBeTruthy();

    fireEvent.click(within(card).getByRole("button", { name: "Undo payment" }));
    expect(await within(card).findByText("Open")).toBeTruthy();
    fireEvent.click(within(card).getByRole("button", { name: "Undo sent" }));
    expect(await within(card).findByText("Draft")).toBeTruthy();
  });

  it("says when invoices, totals or contracts cannot be loaded", async () => {
    api();
    server.use(
      http.get("/api/v1/invoices", () => HttpResponse.json({}, { status: 500 })),
      http.get("/api/v1/invoices/summary", () => HttpResponse.json({}, { status: 500 })),
      http.get("/api/v1/contracts", () => HttpResponse.json({}, { status: 500 })),
    );
    open();
    expect(await screen.findByText("Invoices could not be loaded.")).toBeTruthy();
    expect(await screen.findByText("Monthly totals could not be loaded.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add an invoice" }));
    expect(await screen.findByText("Contracts could not be loaded.")).toBeTruthy();
  });
});
