import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeContract, moneyApi } from "../../mocks/money";
import { renderScreens, server } from "../../mocks/test-server";
import { ContractPage } from "../../mocks/money-pages";

const bank = makeContract();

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

async function addWeek(monday: string, hours = "40") {
  const section = await screen.findByRole("region", { name: "Timesheets" });
  const form = within(section).getByRole("form", { name: "Add a week" });
  fireEvent.change(within(form).getByLabelText("Week starting (a Monday)"), {
    target: { value: monday },
  });
  fireEvent.change(within(form).getByLabelText("Hours"), { target: { value: hours } });
  fireEvent.click(within(form).getByRole("button", { name: "Add week" }));
  return section;
}

describe("Timesheets", () => {
  it("adds a week, then marks it submitted and approved", async () => {
    const fake = api();
    open();
    const section = await addWeek("2027-03-01");
    const row = await within(section).findByRole("row", { name: /1 Mar 2027/ });
    expect(within(row).getByText("Draft")).toBeTruthy();
    expect(fake.timesheets[0]).toMatchObject({ week_start: "2027-03-01", hours: "40.00" });

    fireEvent.click(within(row).getByRole("button", { name: "Mark submitted" }));
    expect(await within(row).findByText("Submitted")).toBeTruthy();
    fireEvent.click(within(row).getByRole("button", { name: "Mark approved" }));
    expect(await within(row).findByText("Approved")).toBeTruthy();
    expect(fake.timesheets[0]?.approved_on).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it("shows a week that waits too long for approval in plain words", async () => {
    const fake = api();
    fake.timesheets.push({
      id: "0193b0a0-0000-7000-8000-0000000000e1",
      contract_id: bank.id,
      week_start: "2027-03-08",
      hours: "40.00",
      submitted_on: "2027-03-12",
      approved_on: null,
      status: "waiting_too_long",
      working_days_waiting: 6,
      created_at: "2027-03-12T12:00:00Z",
      version: 1,
    });
    open();
    const section = await screen.findByRole("region", { name: "Timesheets" });
    expect(await within(section).findByText("Waiting too long: 6 working days")).toBeTruthy();
  });

  it("says why a week is refused", async () => {
    api();
    open();
    const section = await addWeek("2027-03-02");
    expect(await within(section).findByRole("alert")).toHaveProperty(
      "textContent",
      "A week starts on a Monday.",
    );
  });

  it("undoes an approval, and deletes a week after asking", async () => {
    const fake = api();
    open();
    const section = await addWeek("2027-03-01");
    const row = await within(section).findByRole("row", { name: /1 Mar 2027/ });
    fireEvent.click(within(row).getByRole("button", { name: "Mark submitted" }));
    fireEvent.click(await within(row).findByRole("button", { name: "Mark approved" }));
    fireEvent.click(await within(row).findByRole("button", { name: "Undo approval" }));
    expect(await within(row).findByText("Submitted")).toBeTruthy();
    expect(fake.timesheets[0]?.approved_on).toBeNull();

    fireEvent.click(within(row).getByRole("button", { name: "Delete" }));
    fireEvent.click(
      within(row).getByRole("button", { name: "Yes, delete the week of 1 Mar 2027" }),
    );
    expect(await within(section).findByText("No weeks yet.")).toBeTruthy();
    expect(fake.timesheets).toHaveLength(0);
  });

  it("says when a week is already there, and when weeks cannot be loaded", async () => {
    api();
    const first = open();
    await addWeek("2027-03-01");
    const section = await addWeek("2027-03-01");
    expect(await within(section).findByRole("alert")).toHaveProperty(
      "textContent",
      "This contract already has a timesheet for that week.",
    );
    first.unmount();
    server.use(http.get("/api/v1/timesheets", () => HttpResponse.json({}, { status: 500 })));
    open();
    expect(await screen.findByText("Timesheets could not be loaded.")).toBeTruthy();
  });

  it("sends the week's version and explains a change made elsewhere", async () => {
    const fake = api();
    open();
    const section = await addWeek("2027-03-01");
    const row = await within(section).findByRole("row", { name: /1 Mar 2027/ });
    const sheet = fake.timesheets[0];
    if (!sheet) throw new Error("no week");
    sheet.version = 5; // someone changed it in another tab
    fireEvent.click(within(row).getByRole("button", { name: "Mark submitted" }));
    expect(await within(row).findByRole("alert")).toHaveProperty(
      "textContent",
      "This changed in another tab or device. The latest is shown now; check it and try again.",
    );
    expect(sheet.submitted_on).toBeNull();
  });
});
