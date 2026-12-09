import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it } from "vitest";

import { resetGap, storedGap } from "../lib/rate-gap";
import { renderScreens, server } from "../mocks/test-server";
import Settings from "./settings";

function open() {
  return renderScreens({ "/settings": Settings, "/sign-in": () => <h1>Sign in</h1> }, "/settings");
}

beforeEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

describe("Settings", () => {
  it("switches the theme and shows the choice as checked", async () => {
    open();
    const appearance = await screen.findByRole("group", { name: "Appearance" });
    expect(
      within(appearance).getByRole<HTMLInputElement>("radio", { name: "System" }).checked,
    ).toBe(true);

    fireEvent.click(within(appearance).getByRole("radio", { name: "Dark" }));

    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(within(appearance).getByRole<HTMLInputElement>("radio", { name: "Dark" }).checked).toBe(
      true,
    );
  });

  it("shows the signed-in email and signs out", async () => {
    let loggedOut = false;
    server.use(
      http.post("/auth/logout", () => {
        loggedOut = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    open();

    const account = await screen.findByRole("region", { name: "Account" });
    expect(await within(account).findByText("ravi@example.com")).toBeTruthy();
    fireEvent.click(within(account).getByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeTruthy();
    expect(loggedOut).toBe(true);
  });

  it("says in plain words what is coming", async () => {
    open();
    for (const name of ["Notifications", "Connected email", "Autopilot"]) {
      const section = await screen.findByRole("region", { name });
      expect(section.textContent).toMatch(/Coming soon/);
    }
  });
});

describe("Pay estimates", () => {
  it("saves a new range, refuses a bad one, and Reset goes back to 15–25", async () => {
    resetGap();
    open();
    const section = await screen.findByRole("region", { name: "Pay estimates" });
    const lowest = within(section).getByRole<HTMLInputElement>("textbox", { name: "Lowest %" });
    const highest = within(section).getByRole<HTMLInputElement>("textbox", { name: "Highest %" });
    expect([lowest.value, highest.value]).toEqual(["15", "25"]);

    fireEvent.change(lowest, { target: { value: "30" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save range" }));
    expect(
      within(section).getByText("The first number must not be bigger than the second."),
    ).toBeTruthy();
    expect(storedGap()).toEqual({ min: 15, max: 25 });

    fireEvent.change(lowest, { target: { value: "10" } });
    fireEvent.change(highest, { target: { value: "20" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save range" }));
    expect(storedGap()).toEqual({ min: 10, max: 20 });
    expect(
      within(section).getByText(
        "Saved. Example: $70 ÷ 1.20 = $58.33 and $70 ÷ 1.10 = $63.64, so $70/hr C2C ≈ $58–64/hr W2.",
      ),
    ).toBeTruthy();

    fireEvent.click(within(section).getByRole("button", { name: "Reset" }));
    expect(storedGap()).toEqual({ min: 15, max: 25 });
    expect(lowest.value).toBe("15");
  });
});
