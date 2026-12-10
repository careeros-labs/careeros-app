import type { Availability } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { AvailabilitySection } from "./availability-section";

function open() {
  renderScreens({ "/settings": AvailabilitySection }, "/settings");
  return screen.findByRole("region", { name: "When can you take calls?" });
}

describe("Availability windows", () => {
  it("shows the saved times, adds one and saves them all", async () => {
    const saved: Availability[] = [];
    server.use(
      http.get("/api/v1/availability", () =>
        HttpResponse.json({
          time_zone: "America/Chicago",
          weekly: [{ weekday: 1, starts: "09:00:00", ends: "11:30:00" }],
          dates: [{ on: "2027-03-06", starts: "10:00:00", ends: "12:00:00" }],
        }),
      ),
      http.put("/api/v1/availability", async ({ request }) => {
        const body = (await request.json()) as Availability;
        saved.push(body);
        return HttpResponse.json(body);
      }),
    );
    const section = await open();
    expect(await within(section).findByDisplayValue("America/Chicago")).toBeTruthy();
    expect(within(section).getByDisplayValue("Tuesday")).toBeTruthy();
    expect(within(section).getByDisplayValue("2027-03-06")).toBeTruthy();

    fireEvent.click(within(section).getByRole("button", { name: "Add a weekly time" }));
    const days = within(section).getAllByLabelText<HTMLSelectElement>("Every");
    fireEvent.change(days[1]!, { target: { value: "3" } });
    const ends = within(section).getAllByLabelText<HTMLInputElement>("To");
    fireEvent.change(ends[2]!, { target: { value: "16:00" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save" }));

    expect(await within(section).findByText("Saved.")).toBeTruthy();
    expect(saved).toEqual([
      {
        time_zone: "America/Chicago",
        weekly: [
          { weekday: 1, starts: "09:00", ends: "11:30" },
          { weekday: 3, starts: "09:00", ends: "16:00" },
        ],
        dates: [{ on: "2027-03-06", starts: "10:00", ends: "12:00" }],
      },
    ]);
  });

  it("refuses a time that ends before it starts and sends nothing", async () => {
    let sent = false;
    server.use(
      http.put("/api/v1/availability", () => {
        sent = true;
        return HttpResponse.json({});
      }),
    );
    const section = await open();
    expect(await within(section).findByText(/No times saved/)).toBeTruthy();
    fireEvent.click(within(section).getByRole("button", { name: "Add a weekly time" }));
    fireEvent.change(within(section).getByLabelText("To"), { target: { value: "08:00" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save" }));
    expect(within(section).getByText("Each time must end after it starts.")).toBeTruthy();
    expect(sent).toBe(false);
  });

  it("says so when the times cannot be loaded, with Try again", async () => {
    server.use(
      http.get("/api/v1/availability", () =>
        HttpResponse.json({ error: { code: "internal_error", message: "" } }, { status: 500 }),
      ),
    );
    const section = await open();
    expect(await within(section).findByText(/could not be loaded/)).toBeTruthy();
    expect(within(section).getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
