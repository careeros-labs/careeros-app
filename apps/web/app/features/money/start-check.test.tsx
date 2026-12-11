import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeContract, moneyApi } from "../../mocks/money";
import { renderScreens, server } from "../../mocks/test-server";
import { ContractPage } from "../../mocks/money-pages";

function open(api = moneyApi([], [makeContract()])) {
  server.use(...api.handlers);
  renderScreens(
    { "/money/contracts/:contractId": ContractPage },
    `/money/contracts/${makeContract().id}`,
  );
  return api;
}

describe("Between offer and start", () => {
  it("shows the 4 steps and the vendors to keep warm, never the contract's own", async () => {
    open();
    const box = await screen.findByRole("region", { name: "Between offer and start" });
    expect(within(box).getByText(/An offer is not a start date yet/)).toBeTruthy();
    expect(within(box).getAllByRole("checkbox")).toHaveLength(4);
    expect(within(box).getByText(/this vendor answered you most recently/)).toBeTruthy();
    const vendor = within(box).getByRole("link", { name: "Lakeside Talent" });
    expect(vendor.getAttribute("href")).toBe("/network?tab=rtr&vendor=Lakeside+Talent");
    expect(within(box).queryByText("Arjun Staffing")).toBeNull();
    expect(within(box).queryByText(/fall through/i)).toBeNull();
  });

  it("ticks and unticks a step", async () => {
    open();
    const box = await screen.findByRole("region", { name: "Between offer and start" });
    const step = within(box).getByRole("checkbox", { name: "Background check done" });
    fireEvent.click(step);
    await waitFor(() => expect((step as HTMLInputElement).checked).toBe(true));
    fireEvent.click(step);
    await waitFor(() => expect((step as HTMLInputElement).checked).toBe(false));
  });

  it("waits for a save before the same step can change again", async () => {
    const api = open();
    const sent: string[] = [];
    server.events.on("request:start", ({ request }) => {
      if (request.url.includes("/start-check/")) sent.push(request.method);
    });
    const box = await screen.findByRole("region", { name: "Between offer and start" });
    const step = within(box).getByRole("checkbox", { name: "Work order or contract signed" });
    fireEvent.click(step);
    expect((step as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(step);
    await waitFor(() => expect((step as HTMLInputElement).checked).toBe(true));
    await waitFor(() => expect((step as HTMLInputElement).disabled).toBe(false));
    server.events.removeAllListeners();
    expect(sent).toEqual(["PUT"]);
    expect(api.startSwitch.on).toBe(true);
  });

  it("marks a quiet step calmly", async () => {
    const api = open();
    const id = makeContract().id;
    server.use(
      http.get("/api/v1/contracts/:id/start-check", () =>
        HttpResponse.json({
          contract_id: id,
          on: true,
          active: true,
          vendors: [],
          steps: [
            {
              key: "equipment",
              title: "Laptop and other equipment received",
              why: "Day one goes better with it in hand.",
              path: "/inbox",
              done_at: null,
              quiet: true,
            },
          ],
        }),
      ),
    );
    expect(api.startSwitch.on).toBe(true);
    const quiet = await screen.findByText("Quiet for 5 days");
    expect(quiet.className).toContain("bg-warn-bg");
    expect(screen.getByText("No other vendors written down yet.")).toBeTruthy();
  });

  it("turns off with one click and back on", async () => {
    const api = open();
    const box = await screen.findByRole("region", { name: "Between offer and start" });
    fireEvent.click(within(box).getByRole("button", { name: "Turn this off" }));
    const again = await screen.findByRole("button", { name: "Turn it back on" });
    expect(api.startSwitch.on).toBe(false);
    expect(screen.queryByRole("region", { name: "Between offer and start" })).toBeNull();
    fireEvent.click(again);
    expect(await screen.findByRole("region", { name: "Between offer and start" })).toBeTruthy();
  });

  it("is gone after the first approved timesheet", async () => {
    const api = moneyApi([], [makeContract()]);
    api.timesheets.push({
      id: "0193b0a0-0000-7000-8000-0000000000f1",
      contract_id: makeContract().id,
      week_start: "2027-01-04",
      hours: "40.00",
      submitted_on: "2027-01-08",
      approved_on: "2027-01-11",
      status: "approved",
      working_days_waiting: 0,
      created_at: "2027-01-08T12:00:00Z",
      version: 2,
    });
    open(api);
    await screen.findByRole("region", { name: "Runway" });
    expect(screen.queryByRole("region", { name: "Between offer and start" })).toBeNull();
    expect(screen.queryByText(/start check is off/)).toBeNull();
  });

  it("says so when it cannot load", async () => {
    open();
    server.use(
      http.get("/api/v1/contracts/:id/start-check", () =>
        HttpResponse.json({ error: { code: "internal" } }, { status: 500 }),
      ),
    );
    expect(await screen.findByText(/The start check could not be loaded/)).toBeTruthy();
  });
});
