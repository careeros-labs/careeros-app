import { fireEvent, screen, within } from "@testing-library/react";
import { createRef } from "react";
import { beforeEach, describe, expect, it } from "vitest";

import { rememberJob } from "../lib/recent-jobs";
import { renderScreens } from "../mocks/test-server";
import { CommandPalette } from "./command-palette";

const palette = createRef<HTMLDialogElement>();

function Page() {
  return <CommandPalette ref={palette} />;
}

function open() {
  renderScreens({ "/": Page, "/jobs": Page, "/applications": Page, "/jobs/:id": Page }, "/");
  palette.current?.showModal();
  return screen.getByRole("combobox", { name: "Go to or search" });
}

function address() {
  return screen.getByRole("status", { name: "Address" }).textContent;
}

beforeEach(() => localStorage.clear());

describe("CommandPalette", () => {
  it("lists the places, filters as you type, and Enter opens the chosen one", () => {
    const input = open();
    expect(screen.getByRole("option", { name: "Applications" })).toBeTruthy();

    fireEvent.change(input, { target: { value: "app" } });
    const options = screen.getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["Search jobs for “app”", "Applications"]);

    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(screen.getByRole("option", { name: "Applications" }).getAttribute("aria-selected")).toBe(
      "true",
    );
    expect(input.getAttribute("aria-activedescendant")).toBe(
      screen.getByRole("option", { name: "Applications" }).id,
    );
    fireEvent.keyDown(input, { key: "Enter" });

    expect(address()).toBe("/applications");
    expect(palette.current?.open).toBe(false);
  });

  it("lists Saved searches and Autopilot as pages under their place, after the places", () => {
    open();
    const labels = screen.getAllByRole("option").map((o) => o.textContent);
    expect(labels.slice(-2)).toEqual([
      "Saved searches, page in Jobs",
      "Autopilot, page in Settings",
    ]);
    expect(labels.indexOf("Settings")).toBeLessThan(labels.indexOf("Saved searches, page in Jobs"));
  });

  it("searches jobs for the typed text", () => {
    const input = open();
    fireEvent.change(input, { target: { value: "python dev" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(address()).toBe("/jobs?q=python+dev");
  });

  it("shows recent jobs and opens one", () => {
    rememberJob({ id: "j1", title: "Senior Data Engineer" });
    const input = open();
    fireEvent.change(input, { target: { value: "senior" } });
    fireEvent.click(screen.getByRole("option", { name: "Senior Data Engineer, recent job" }));
    expect(address()).toBe("/jobs/j1");
  });

  it("wraps around with the arrow keys and closes with Escape", () => {
    const input = open();
    fireEvent.keyDown(input, { key: "ArrowUp" });
    const last = screen.getAllByRole("option").at(-1);
    expect(last?.getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(input, { key: "Escape" });
    expect(palette.current?.open).toBe(false);
  });

  it("lists the keyboard shortcuts", () => {
    open();
    const list = screen.getByRole("region", { name: "Keyboard shortcuts" });
    expect(within(list).getByText("G then J")).toBeTruthy();
    for (const keys of ["J / K", "Enter or O", "S", "P", "A", "E", "?"]) {
      expect(within(list).getByText(keys)).toBeTruthy();
    }
  });
});
