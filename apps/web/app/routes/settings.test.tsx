import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it } from "vitest";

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
