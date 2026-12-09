import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { makeContract, moneyApi } from "../../mocks/money";
import { renderScreens, server } from "../../mocks/test-server";
import { ContractPage } from "./contract-page";

const bank = makeContract();
const inDays = (n: number) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);

function api() {
  const fake = moneyApi([], [bank]);
  server.use(...fake.handlers);
  return fake;
}

function open() {
  return renderScreens(
    { "/money/contracts/:contractId": ContractPage },
    `/money/contracts/${bank.id}`,
  );
}

async function section() {
  return screen.findByRole("region", { name: "Insurance" });
}

function fill(scope: HTMLElement, label: string, value: string) {
  fireEvent.change(within(scope).getByLabelText(label), { target: { value } });
}

describe("Insurance", () => {
  it("adds what the contract requires, then a policy that covers it", async () => {
    const fake = api();
    open();
    const box = await section();
    const need = within(box).getByRole("form", { name: "Add required cover" });
    fill(need, "Kind of insurance", "professional_liability");
    fill(need, "Minimum cover ($)", "2000000");
    fireEvent.click(within(need).getByRole("button", { name: "Add requirement" }));
    const missing = await within(box).findByRole("listitem", { name: /Professional liability/ });
    expect(within(missing).getByText("Missing")).toBeTruthy();

    const add = within(box).getByRole("form", { name: "Add a policy" });
    fill(add, "Kind", "professional_liability");
    fill(add, "Insurer", "Example Mutual");
    fill(add, "Policy number (optional)", "PL-123");
    fill(add, "Cover per claim ($)", "2000000");
    fill(add, "Expires on", inDays(200));
    fireEvent.click(within(add).getByRole("button", { name: "Save policy" }));
    await waitFor(() => expect(within(missing).getByText("Covered")).toBeTruthy());
    expect(fake.policies[0]).toMatchObject({ insurer: "Example Mutual", policy_number: "PL-123" });
    const policies = within(box).getByRole("list", { name: "Your policies" });
    expect(
      within(policies).getByRole("button", { name: "Delete the Example Mutual policy" }),
    ).toBeTruthy();
  });

  it("shows a policy that is expiring, and removes a requirement", async () => {
    const fake = api();
    fake.needs.push({
      id: "0193b0a0-0000-7000-8000-0000000000f9",
      contract_id: bank.id,
      kind: "general_liability",
      minimum_amount: "1000000.00",
    });
    open();
    const box = await section();
    const add = within(box).getByRole("form", { name: "Add a policy" });
    fill(add, "Kind", "general_liability");
    fill(add, "Insurer", "Example Casualty");
    fill(add, "Cover per claim ($)", "1000000");
    fill(add, "Expires on", inDays(10));
    fireEvent.click(within(add).getByRole("button", { name: "Save policy" }));
    const row = await within(box).findByRole("listitem", { name: /General liability/ });
    await waitFor(() => expect(within(row).getByText("Expiring")).toBeTruthy());
    fireEvent.click(within(row).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(fake.needs).toHaveLength(0));
  });
});
