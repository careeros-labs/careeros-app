import type { DigestSettingsIn, DigestSettingsOut } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { DigestSection } from "./digest-section";

const ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

function serve(start: DigestSettingsOut) {
  let now = start;
  const sent: DigestSettingsIn[] = [];
  server.use(
    http.get("/api/v1/today/digest/settings", () => HttpResponse.json(now)),
    http.put("/api/v1/today/digest/settings", async ({ request }) => {
      const body = (await request.json()) as DigestSettingsIn;
      sent.push(body);
      now = body;
      return HttpResponse.json(body);
    }),
  );
  return sent;
}

function open() {
  renderScreens({ "/settings": DigestSection }, "/settings");
  return screen.findByRole("region", { name: "Daily digest" });
}

describe("Daily digest settings", () => {
  it("is off until turned on, at 08:30 in this browser's time zone, never emailed", async () => {
    const sent = serve({ on: false, time: "08:30", time_zone: null });
    const section = await open();
    expect(await within(section).findByText(/Off\./)).toBeTruthy();
    expect(section.textContent).toContain("Shown on Today only; never emailed or pushed.");

    fireEvent.click(within(section).getByRole("button", { name: "Turn on" }));
    expect(await within(section).findByText(`On at 08:30 (${ZONE}).`)).toBeTruthy();
    expect(sent).toEqual([{ on: true, time: "08:30", time_zone: ZONE }]);

    fireEvent.click(within(section).getByRole("button", { name: "Turn off" }));
    expect(await within(section).findByText(/Off\./)).toBeTruthy();
    expect(sent[1]).toEqual({ on: false, time: "08:30", time_zone: ZONE });
  });

  it("saves a new time", async () => {
    const sent = serve({ on: true, time: "08:30", time_zone: "America/Chicago" });
    const section = await open();
    const time = await within(section).findByLabelText<HTMLInputElement>("Digest time");
    fireEvent.change(time, { target: { value: "07:15" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save time" }));
    expect(await within(section).findByText("On at 07:15 (America/Chicago).")).toBeTruthy();
    expect(sent).toEqual([{ on: true, time: "07:15", time_zone: "America/Chicago" }]);
  });
});
