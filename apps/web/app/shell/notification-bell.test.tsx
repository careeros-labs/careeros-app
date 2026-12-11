import type { NotificationsOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../mocks/test-server";
import { NotificationBell } from "./notification-bell";

// Fictional data only.
const FEED: NotificationsOut = {
  unread: 2,
  quiet: false,
  items: [
    {
      id: "stage_changed:1",
      kind: "stage_changed",
      title: "Senior Data Engineer",
      text: "Moved to Screening",
      at: "2026-12-10T09:00:00Z",
      href: "/applications?open=0193b0a0-0000-7000-8000-0000000000f1",
      unread: true,
    },
    {
      id: "support_reply:2",
      kind: "support_reply",
      title: "Support",
      text: "Support answered your question",
      at: "2026-12-09T09:00:00Z",
      href: "/settings",
      unread: true,
    },
  ],
};

function bell(feed: NotificationsOut = FEED) {
  let read = 0;
  let now = feed;
  server.use(
    http.get("/api/v1/notifications", () => HttpResponse.json(now)),
    http.post("/api/v1/notifications/read", () => {
      read += 1;
      now = {
        unread: 0,
        quiet: false,
        items: now.items.map((item) => ({ ...item, unread: false })),
      };
      return new HttpResponse(null, { status: 204 });
    }),
  );
  renderScreens({ "/": NotificationBell }, "/");
  return { reads: () => read };
}

describe("Notification bell (CO-NTF-03)", () => {
  it("says how many are new, in its name", async () => {
    bell();
    expect(await screen.findByRole("button", { name: "Notifications, 2 new" })).toBeTruthy();
  });

  it("opens the list as links, marks it seen, and keeps the new marks while open", async () => {
    const api = bell();
    fireEvent.click(await screen.findByRole("button", { name: "Notifications, 2 new" }));
    const list = screen.getByRole("list", { name: "Notifications" });
    const first = within(list).getByRole("link", { name: /Senior Data Engineer/ });
    expect(first.getAttribute("href")).toBe(FEED.items[0]!.href);
    expect(first.textContent).toContain("Moved to Screening");
    expect(within(list).getAllByText("New")).toHaveLength(2);
    await waitFor(() => expect(api.reads()).toBe(1));
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Notifications" }).getAttribute("aria-expanded"),
      ).toBe("true"),
    );
    expect(within(list).getAllByText("New")).toHaveLength(2);
  });

  it("says plainly when there is nothing, and never marks seen without news", async () => {
    const api = bell({ unread: 0, quiet: false, items: [] });
    fireEvent.click(await screen.findByRole("button", { name: "Notifications" }));
    expect(screen.getByText("Nothing new in the last 14 days.")).toBeTruthy();
    expect(api.reads()).toBe(0);
  });

  it("says so in quiet hours: nothing is new until they end", async () => {
    bell({ ...FEED, unread: 0, quiet: true });
    fireEvent.click(await screen.findByRole("button", { name: "Notifications" }));
    expect(screen.getByText("Quiet hours: nothing shows as new until they end.")).toBeTruthy();
  });

  it("Esc closes it and gives focus back to the bell", async () => {
    bell();
    const button = await screen.findByRole("button", { name: "Notifications, 2 new" });
    fireEvent.click(button);
    fireEvent.keyDown(document.body, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("list", { name: "Notifications" })).toBeNull());
    expect(document.activeElement?.getAttribute("aria-controls")).toBeTruthy();
  });
});
