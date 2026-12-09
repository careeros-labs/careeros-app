import type { FollowUpWaits } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { FollowUpSettings } from "./follow-up-settings";

function open() {
  renderScreens({ "/settings": FollowUpSettings }, "/settings");
  return screen.findByRole("region", { name: "Follow-ups" });
}

describe("Follow-up settings", () => {
  it("shows the two waits and saves new ones", async () => {
    const saved: FollowUpWaits[] = [];
    server.use(
      http.get("/api/v1/follow-ups/settings", () =>
        HttpResponse.json({ follow_up_days: 7, ghost_days: 21 }),
      ),
      http.put("/api/v1/follow-ups/settings", async ({ request }) => {
        const body = (await request.json()) as FollowUpWaits;
        saved.push(body);
        return HttpResponse.json(body);
      }),
    );
    const section = await open();
    const followUp =
      await within(section).findByLabelText<HTMLInputElement>("Days before a follow-up");
    const ghost = within(section).getByLabelText<HTMLInputElement>("Days before “no reply?”");
    expect([followUp.value, ghost.value]).toEqual(["7", "21"]);

    fireEvent.change(followUp, { target: { value: "5" } });
    fireEvent.change(ghost, { target: { value: "30" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save" }));

    expect(await within(section).findByText("Saved.")).toBeTruthy();
    expect(saved).toEqual([{ follow_up_days: 5, ghost_days: 30 }]);
  });

  it("refuses numbers out of range and sends nothing", async () => {
    let sent = false;
    server.use(
      http.put("/api/v1/follow-ups/settings", () => {
        sent = true;
        return HttpResponse.json({});
      }),
    );
    const section = await open();
    fireEvent.change(await within(section).findByLabelText("Days before a follow-up"), {
      target: { value: "0" },
    });
    fireEvent.click(within(section).getByRole("button", { name: "Save" }));
    expect(
      within(section).getByText("Use 1 to 60 days for a follow-up and 7 to 90 for “no reply?”."),
    ).toBeTruthy();
    expect(sent).toBe(false);
  });

  it("says so when the settings cannot be loaded, with Try again", async () => {
    server.use(
      http.get("/api/v1/follow-ups/settings", () =>
        HttpResponse.json({ error: { code: "internal_error", message: "" } }, { status: 500 }),
      ),
    );
    const section = await open();
    expect(await within(section).findByText(/could not be loaded/)).toBeTruthy();
    expect(within(section).getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
