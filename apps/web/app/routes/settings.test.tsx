import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it } from "vitest";

import { letterKeysOn } from "../lib/letter-keys";
import { resetGap, storedGap } from "../lib/rate-gap";
import { SOURCES } from "../mocks/sources";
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

  it("turns single-letter keyboard shortcuts off and on with a labelled switch", async () => {
    open();
    const toggle = await screen.findByRole<HTMLInputElement>("switch", {
      name: "Single-letter keyboard shortcuts",
    });
    expect(toggle.checked).toBe(true);
    // A real form control, so Tab reaches it and Space flips it.
    toggle.focus();
    expect(document.activeElement).toBe(toggle);

    fireEvent.click(toggle);
    expect(toggle.checked).toBe(false);
    expect(letterKeysOn()).toBe(false);
    expect(screen.getByText("Off")).toBeTruthy();

    fireEvent.click(toggle);
    expect(letterKeysOn()).toBe(true);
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

describe("Export", () => {
  it("is a plain download link to the CSV file, which opens in Excel", async () => {
    open();
    const section = await screen.findByRole("region", { name: "Export" });
    const link = within(section).getByRole("link", { name: "Download my applications (CSV)" });
    expect(link.getAttribute("href")).toBe("/api/v1/applications/export.csv");
    expect(link.hasAttribute("download")).toBe(true);
    expect(section.textContent).toMatch(/opens in Excel/);
  });
});

describe("Job sources", () => {
  it("shows each board's status with an icon and a word, its last read, jobs and problem", async () => {
    server.use(http.get("/api/v1/sources/health", () => HttpResponse.json(SOURCES)));
    open();
    const section = await screen.findByRole("region", { name: "Job sources" });
    expect(await within(section).findByText("3 boards: 1 OK, 1 failing, 1 paused.")).toBeTruthy();

    const rows = within(section).getAllByRole("row").slice(1);
    const cells = rows.map((row) =>
      within(row)
        .getAllByRole("cell")
        .map((c) => c.textContent),
    );
    expect(cells.map((c) => [c[0], c[1], c[2], c[4], c[5]])).toEqual([
      ["Acme Analytics", "greenhouse", "OK", "42", ""],
      ["Example Bank", "workday", "Failing", "7", "The board did not answer in time."],
      ["Lakeside Talent Partners", "lever", "Paused", "0", "The board's address no longer exists."],
    ]);
    expect(cells[2]?.[3]).toBe("Never");
    expect(rows[0]!.querySelector("svg")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("says so when the boards cannot be loaded, with Try again", async () => {
    server.use(
      http.get("/api/v1/sources/health", () =>
        HttpResponse.json({ error: { code: "internal_error", message: "" } }, { status: 500 }),
      ),
    );
    open();
    const section = await screen.findByRole("region", { name: "Job sources" });
    expect(await within(section).findByText(/Job sources could not be loaded/)).toBeTruthy();
    expect(within(section).getByRole("button", { name: "Try again" })).toBeTruthy();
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
