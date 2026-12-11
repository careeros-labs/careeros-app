import type { NotificationSettings, NotificationsOut } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { NotificationsSection } from "./notifications-section";

// Fictional data only.
function serve(start: NotificationSettings, quiet = false) {
  let now = start;
  const sent: NotificationSettings[] = [];
  server.use(
    http.get("/api/v1/notification-settings", () => HttpResponse.json(now)),
    http.put("/api/v1/notification-settings", async ({ request }) => {
      const body = (await request.json()) as NotificationSettings;
      sent.push(body);
      now = body;
      return HttpResponse.json(body);
    }),
    http.get("/api/v1/notifications", () =>
      HttpResponse.json<NotificationsOut>({ unread: 0, quiet, items: [] }),
    ),
  );
  return sent;
}

function open() {
  renderScreens({ "/settings": NotificationsSection }, "/settings");
  return screen.findByRole("region", { name: "Quiet hours" });
}

describe("Notification settings: quiet hours (CO-AUTO-06)", () => {
  it("is off until turned on, then sends the default window", async () => {
    const sent = serve({ quiet_hours: null });
    const section = await open();
    expect(await within(section).findByText("No quiet hours.")).toBeTruthy();
    fireEvent.click(within(section).getByRole("button", { name: "Turn on" }));
    expect(await within(section).findByText("Quiet from 22:00 to 07:00.")).toBeTruthy();
    expect(sent).toEqual([{ quiet_hours: { start: "22:00", end: "07:00" } }]);
  });

  it("saves new times (the window may cross midnight) and turns off", async () => {
    const sent = serve({ quiet_hours: { start: "21:00", end: "06:30" } });
    const section = await open();
    fireEvent.change(await within(section).findByLabelText("Quiet from"), {
      target: { value: "23:15" },
    });
    fireEvent.click(within(section).getByRole("button", { name: "Save times" }));
    expect(await within(section).findByText("Quiet from 23:15 to 06:30.")).toBeTruthy();
    fireEvent.click(within(section).getByRole("button", { name: "Turn off" }));
    expect(await within(section).findByText("No quiet hours.")).toBeTruthy();
    expect(sent).toEqual([
      { quiet_hours: { start: "23:15", end: "06:30" } },
      { quiet_hours: null },
    ]);
  });

  it("refuses an empty window and says whether it is quiet now", async () => {
    const sent = serve({ quiet_hours: { start: "21:00", end: "06:30" } }, true);
    const section = await open();
    expect(await within(section).findByText("It is quiet now: nothing shows as new.")).toBeTruthy();
    fireEvent.change(within(section).getByLabelText("Quiet to"), { target: { value: "21:00" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save times" }));
    expect(await within(section).findByRole("alert")).toBeTruthy();
    expect(sent).toEqual([]);
  });
});
