import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { NotificationsSection } from "./push-opt-in";

const ENDPOINT = "https://fcm.googleapis.com/fcm/send/fictional-phone";
// base64url with both URL-safe characters: the bytes 1, 2, 3, 0xfb, 0xff.
const KEY = "AQID-_8";

type Answer = "granted" | "denied" | "default";

function pushOn(key = KEY) {
  const sent: { method: string; body: unknown }[] = [];
  server.use(
    http.get("/api/v1/push/config", () => HttpResponse.json({ vapid_public_key: key })),
    http.post("/api/v1/push/subscribe", async ({ request }) => {
      sent.push({ method: "POST", body: await request.json() });
      return new HttpResponse(null, { status: 204 });
    }),
    http.delete("/api/v1/push/subscribe", async ({ request }) => {
      sent.push({ method: "DELETE", body: await request.json() });
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return sent;
}

/** A browser that can do web push; `steps` records what it was asked, in order. */
function fakeBrowser({ answer = "granted" as Answer, subscribed = false } = {}) {
  const steps: string[] = [];
  const subscription = {
    endpoint: ENDPOINT,
    toJSON: () => ({ endpoint: ENDPOINT, keys: { p256dh: "BFictional", auth: "fictional" } }),
    unsubscribe: async () => {
      steps.push("unsubscribe");
      current = null;
      return true;
    },
  };
  let current: typeof subscription | null = subscribed ? subscription : null;
  const notification = {
    permission: (subscribed ? "granted" : "default") as Answer,
    requestPermission: async () => {
      steps.push("ask");
      notification.permission = answer;
      return answer;
    },
  };
  const pushManager = {
    getSubscription: async () => current,
    subscribe: async (options: { applicationServerKey: Uint8Array }) => {
      steps.push(`subscribe ${[...options.applicationServerKey].join(",")}`);
      current = subscription;
      return subscription;
    },
  };
  vi.stubGlobal("Notification", notification);
  vi.stubGlobal("PushManager", function PushManager() {});
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: { getRegistration: async () => ({ pushManager }) },
  });
  return { steps, subscription };
}

function open() {
  renderScreens({ "/settings": NotificationsSection }, "/settings");
}

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "serviceWorker");
});

describe("phone alerts in Settings", () => {
  it("shows no button when the server has push off", async () => {
    let asked = false;
    server.use(
      http.get("/api/v1/push/config", () => {
        asked = true;
        return HttpResponse.json({ vapid_public_key: "" });
      }),
    );
    fakeBrowser();
    open();
    await waitFor(() => expect(asked).toBe(true));
    expect(screen.getByRole("region", { name: "Notifications" }).textContent).toMatch(
      /Coming soon/,
    );
    expect(screen.queryByRole("button", { name: /phone alerts/i })).toBeNull();
  });

  it("asks for permission only after the tap, then saves this browser", async () => {
    const sent = pushOn();
    const browser = fakeBrowser();
    open();
    const button = await screen.findByRole("button", { name: "Turn on phone alerts" });
    expect(browser.steps).toEqual([]);

    fireEvent.click(button);

    expect(await screen.findByText(/Phone alerts are on/)).toBeTruthy();
    expect(browser.steps).toEqual(["ask", "subscribe 1,2,3,251,255"]);
    expect(sent).toEqual([
      {
        method: "POST",
        body: { endpoint: ENDPOINT, keys: { p256dh: "BFictional", auth: "fictional" } },
      },
    ]);
  });

  it("says how to allow alerts when the person says no", async () => {
    const sent = pushOn();
    fakeBrowser({ answer: "denied" });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Turn on phone alerts" }));
    expect(await screen.findByText(/blocked/)).toBeTruthy();
    expect(sent).toEqual([]);
  });

  it("turns alerts off for this browser", async () => {
    const sent = pushOn();
    const browser = fakeBrowser({ subscribed: true });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Turn off phone alerts" }));
    expect(await screen.findByRole("button", { name: "Turn on phone alerts" })).toBeTruthy();
    expect(sent).toEqual([{ method: "DELETE", body: { endpoint: ENDPOINT } }]);
    expect(browser.steps).toEqual(["unsubscribe"]);
  });

  it("explains the Home Screen step where the browser cannot push", async () => {
    pushOn();
    open();
    expect(await screen.findByText(/Add to Home Screen/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /phone alerts/i })).toBeNull();
  });
});
