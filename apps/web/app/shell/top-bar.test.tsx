import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SETTINGS, autopilotApi } from "../mocks/autopilot";
import { renderScreens, server } from "../mocks/test-server";
import { TopBar } from "./top-bar";

function open(settings = { ...SETTINGS, mode: "careful" as const }) {
  const api = autopilotApi({ settings });
  server.use(...api.handlers);
  const onSearch = vi.fn<() => void>();
  renderScreens({ "/": () => <TopBar onSearch={onSearch} /> }, "/");
  return { api, onSearch };
}

describe("TopBar", () => {
  it("has no dead buttons: no Coming soon, bell or Assistant, and no disabled control", async () => {
    open();
    await screen.findByRole("button", { name: /^Autopilot: Ask each time/ });
    expect(screen.queryByText(/coming soon/i)).toBeNull();
    expect(screen.queryByRole("button", { name: /notifications|assistant/i })).toBeNull();
    for (const button of screen.getAllByRole("button")) {
      expect((button as HTMLButtonElement).disabled).toBe(false);
    }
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
});
