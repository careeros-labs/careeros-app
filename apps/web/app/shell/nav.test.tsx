import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { PhoneTabBar, Sidebar } from "./nav";

afterEach(cleanup);

function renderSidebarAt(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Sidebar />
    </MemoryRouter>,
  );
}

function mainLinks() {
  return within(screen.getByRole("navigation", { name: "Main" })).getAllByRole("link");
}

const expected = [
  ["Today", "/"],
  ["Jobs", "/jobs"],
  ["Applications", "/applications"],
  ["Inbox", "/inbox"],
  ["Network", "/network"],
  ["Money", "/money"],
  ["Me", "/me"],
  ["Settings", "/settings"],
];

describe("Sidebar", () => {
  it("shows the 7 places and Settings, in order, with their URLs", () => {
    renderSidebarAt("/");
    expect(mainLinks().map((a) => [a.textContent, a.getAttribute("href")])).toEqual(expected);
  });

  it("marks only the current place with aria-current", () => {
    renderSidebarAt("/jobs");
    const current = mainLinks().filter((a) => a.getAttribute("aria-current") === "page");
    expect(current.map((a) => a.textContent)).toEqual(["Jobs"]);
  });

  it("marks the place as current on a page inside it", () => {
    renderSidebarAt("/jobs/J-12");
    const current = mainLinks().filter((a) => a.getAttribute("aria-current") === "page");
    expect(current.map((a) => a.textContent)).toEqual(["Jobs"]);
  });

  it("keeps Jobs, Network and Settings current on the pages that moved under them", () => {
    for (const [path, label] of [
      ["/saved-searches", "Jobs"],
      ["/events", "Network"],
      ["/autopilot", "Settings"],
    ] as const) {
      cleanup();
      renderSidebarAt(path);
      const current = mainLinks().filter((a) => a.getAttribute("aria-current") === "page");
      expect(current.map((a) => a.textContent)).toEqual([label]);
    }
  });

  it("switches the toggle between collapse and expand", () => {
    renderSidebarAt("/");
    fireEvent.click(screen.getByRole("button", { name: "Collapse the sidebar" }));
    expect(screen.getByRole("button", { name: "Expand the sidebar" })).toBeTruthy();
  });
});

function renderTabsAt(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <PhoneTabBar />
    </MemoryRouter>,
  );
  const tabs = within(screen.getByRole("navigation", { name: "Tabs" })).getAllByRole("link");
  return tabs.filter((a) => a.getAttribute("aria-current") === "page").map((a) => a.textContent);
}

describe("PhoneTabBar", () => {
  it("marks More as current on the places that live on the More page", () => {
    for (const path of [
      "/more",
      "/network",
      "/events",
      "/money",
      "/me",
      "/settings",
      "/me?resume=1",
    ]) {
      cleanup();
      expect(renderTabsAt(path)).toEqual(["More"]);
    }
  });

  it("marks the tab itself on a tab bar place, and only that one", () => {
    expect(renderTabsAt("/jobs/J-12")).toEqual(["Jobs"]);
    cleanup();
    expect(renderTabsAt("/")).toEqual(["Today"]);
    cleanup();
    expect(renderTabsAt("/saved-searches")).toEqual(["Jobs"]);
  });
});
