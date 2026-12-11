import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";

import { SETTINGS, autopilotApi } from "../mocks/autopilot";
import { NO_MAILBOX, renderScreens, server } from "../mocks/test-server";
import { TopBar } from "./top-bar";

const careful = { ...SETTINGS, mode: "careful" as const };

function open(settings: typeof SETTINGS = careful, mailConnected = true) {
  const api = autopilotApi({ settings });
  server.use(...api.handlers);
  server.use(
    http.get("/api/v1/mail/status", () =>
      HttpResponse.json({ ...NO_MAILBOX, connected: mailConnected }),
    ),
  );
  const onSearch = vi.fn<() => void>();
  const onAssistant = vi.fn<() => void>();
  renderScreens({ "/": () => <TopBar onSearch={onSearch} onAssistant={onAssistant} /> }, "/");
  return { api, onSearch, onAssistant };
}

describe("TopBar", () => {
  it("has no dead buttons: no Coming soon, and no disabled control", async () => {
    open();
    await screen.findByRole("button", { name: /^Autopilot: Ask each time/ });
    expect(screen.queryByText(/coming soon/i)).toBeNull();
    // The bell is there now (CO-NTF-03): GET /notifications exists.
    expect(await screen.findByRole("button", { name: /^Notifications/ })).toBeTruthy();
    for (const button of screen.getAllByRole("button")) {
      expect((button as HTMLButtonElement).disabled).toBe(false);
    }
  });

  it("opens the assistant", async () => {
    const { onAssistant } = open();
    await screen.findByRole("button", { name: /^Autopilot/ });
    fireEvent.click(screen.getByRole("button", { name: /^Ask/ }));
    expect(onAssistant).toHaveBeenCalled();
  });

  it("opens search", async () => {
    const { onSearch } = open();
    await screen.findByRole("button", { name: /^Autopilot/ });
    fireEvent.click(screen.getByRole("button", { name: /Search/ }));
    expect(onSearch).toHaveBeenCalled();
  });

  it("explains first, asks to confirm, pauses, and undoes", async () => {
    const { api } = open();
    const pill = await screen.findByRole("button", { name: "Autopilot: Ask each time" });
    fireEvent.click(pill);
    expect(screen.getByText(/Gmail reading continues/)).toBeTruthy();
    expect(screen.getByText(/Nothing is sent without your click\./)).toBeTruthy();
    expect(screen.queryByText(/leaves your Mac/)).toBeNull();
    expect(screen.getByRole("link", { name: "Settings" }).getAttribute("href")).toBe("/settings");
    // Nothing is paused by opening the explanation.
    expect(api.sent).toEqual([]);

    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    expect(api.sent).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Pause for 7 days" }));

    expect(await screen.findByText("Autopilot is paused for 7 days.")).toBeTruthy();
    expect(api.sent[0]?.path).toBe("/api/v1/autopilot/pause");
    expect(await screen.findByRole("button", { name: "Paused" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /^Undo/ }));
    await waitFor(() => expect(api.sent[1]?.body).toEqual({ until: null }));
    expect(await screen.findByRole("button", { name: "Autopilot: Ask each time" })).toBeTruthy();
  });

  it("a person who keeps running changes nothing", async () => {
    const { api } = open();
    fireEvent.click(await screen.findByRole("button", { name: /^Autopilot/ }));
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    fireEvent.click(screen.getByRole("button", { name: "Keep running" }));
    expect(api.sent).toEqual([]);
  });

  it("pauses through the 7th day from today, not the 8th", async () => {
    const { api } = open();
    fireEvent.click(await screen.findByRole("button", { name: /^Autopilot/ }));
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    fireEvent.click(screen.getByRole("button", { name: "Pause for 7 days" }));
    await screen.findByText("Autopilot is paused for 7 days.");
    const d = new Date();
    d.setDate(d.getDate() + 6);
    const local = d.toLocaleDateString("en-CA");
    expect(api.sent[0]?.body).toEqual({ until: local });
  });

  it("with Autopilot off, offers no Pause and says where to turn it on", async () => {
    open({ ...SETTINGS, mode: "off" });
    fireEvent.click(await screen.findByRole("button", { name: "Autopilot: Off" }));
    expect(screen.queryByRole("button", { name: "Pause" })).toBeNull();
    expect(screen.getByText(/Turn it on in/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Autopilot rules" }).getAttribute("href")).toBe(
      "/autopilot?tab=runs",
    );
  });

  it("does not talk about Gmail when no mailbox is connected", async () => {
    open(careful, false);
    fireEvent.click(await screen.findByRole("button", { name: /^Autopilot/ }));
    expect(screen.queryByText(/Gmail/)).toBeNull();
    expect(screen.getByRole("button", { name: "Pause" })).toBeTruthy();
  });

  it("says it is waiting, not Ask each time, when a still-looking answer is due", async () => {
    open({ ...careful, still_looking_due: true });
    const pill = await screen.findByRole("button", { name: "Autopilot: Waiting for you" });
    fireEvent.click(pill);
    expect(screen.getByText(/Answer .still looking/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Your submit card" }).getAttribute("href")).toBe(
      "/me#submit-card",
    );
  });

  it("shows an error outside the panel when Undo fails", async () => {
    const { api } = open();
    fireEvent.click(await screen.findByRole("button", { name: /^Autopilot/ }));
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    fireEvent.click(screen.getByRole("button", { name: "Pause for 7 days" }));
    await screen.findByText("Autopilot is paused for 7 days.");
    server.use(http.post("/api/v1/autopilot/pause", () => HttpResponse.json({}, { status: 500 })));
    fireEvent.click(screen.getByRole("button", { name: /^Undo/ }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/still paused/);
    expect(api.sent.length).toBe(1);
  });

  it("returns focus to the pill after Escape and after Pause", async () => {
    open();
    const pill = await screen.findByRole("button", { name: /^Autopilot/ });
    fireEvent.click(pill);
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(document.activeElement).toBe(pill));
    fireEvent.click(pill);
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    fireEvent.click(screen.getByRole("button", { name: "Pause for 7 days" }));
    await screen.findByText("Autopilot is paused for 7 days.");
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Paused"));
  });

  it("tells a person with few grace days left, calmly, before they confirm a pause", async () => {
    server.use(
      http.get("/api/v1/me/status", () =>
        HttpResponse.json({
          checked: "2026-12-01",
          clocks: [],
          note: "",
          rules_may_have_changed: false,
          h1b_grace: { ended: false, days_left: 15, total_days: 60, ends_on: "2026-12-25" },
        }),
      ),
    );
    open();
    fireEvent.click(await screen.findByRole("button", { name: /^Autopilot/ }));
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    expect(
      await screen.findByText(
        "You have 15 H-1B grace days left. Pausing stops prepared applications for 7 days. It is your choice.",
      ),
    ).toBeTruthy();
  });

  it("says the OPT jobless limit is reached in the pause confirm when the days are used up", async () => {
    server.use(
      http.get("/api/v1/me/status", () =>
        HttpResponse.json({
          checked: "2026-12-01",
          clocks: [],
          note: "",
          rules_may_have_changed: false,
          unemployment: { days_left: -2, days_used: 92, limit: 90 },
        }),
      ),
    );
    open();
    fireEvent.click(await screen.findByRole("button", { name: /^Autopilot/ }));
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    expect(
      await screen.findByText(
        "OPT jobless days: limit reached — talk to your DSO today. Pausing stops prepared applications for 7 days. It is your choice.",
      ),
    ).toBeTruthy();
  });
});
