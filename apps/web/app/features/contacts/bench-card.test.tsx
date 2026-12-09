import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CONTACT, PREFERENCES, PROFILE } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import { BenchCard } from "./bench-card";
import { benchCardText } from "./bench-card-text";

function profileApi() {
  server.use(
    http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
    http.get("/api/v1/profiles/:id/preferences", () =>
      HttpResponse.json({ ...PREFERENCES, work_status: "green_card", work_status_consent: true }),
    ),
    http.get("/api/v1/profiles/:id/contact", () => HttpResponse.json(CONTACT)),
  );
}

afterEach(() => vi.restoreAllMocks());

describe("Bench card text", () => {
  it("uses saved facts only and leaves out lines with no value", () => {
    const text = benchCardText({
      details: CONTACT,
      preferences: { ...PREFERENCES, work_status: "green_card" },
      accountName: "Ravi",
      showWorkStatus: false,
      available: " ",
      earlierRoles: "",
    });
    expect(text.split("\n")).toEqual([
      "Ravi Kumar · Data Engineer",
      "Location: Austin, TX",
      "Rate: $65/hr C2C",
      "Experience: 8 years",
      "Top skills: Python, Spark",
      "LinkedIn: https://www.linkedin.com/in/ravi-example",
      "Recent roles:",
      "- Data Engineer at Example Bank (current)",
    ]);
  });

  it("shows the work status only when allowed, and at most 3 roles", () => {
    const text = benchCardText({
      details: CONTACT,
      preferences: { ...PREFERENCES, work_status: "green_card" },
      accountName: null,
      showWorkStatus: true,
      available: "2 weeks notice",
      earlierRoles: "Data Engineer at Example Bank\nETL Developer at Acme\n\nIntern at Old Co",
    });
    expect(text).toContain("Work status: Green card holder");
    expect(text).toContain("Available: 2 weeks notice");
    expect(text).not.toContain("Intern at Old Co");
  });

  it("is empty when nothing is saved", () => {
    const empty = { details: null, preferences: null, accountName: null, showWorkStatus: true };
    expect(benchCardText({ ...empty, available: "", earlierRoles: "" })).toBe("");
  });
});

describe("Bench card", () => {
  it("asks for a profile first when there is none", async () => {
    renderScreens({ "/": BenchCard }, "/");
    expect(await screen.findByRole("link", { name: "Set up your profile" })).toBeTruthy();
  });

  it("says when the profile could not load", async () => {
    server.use(
      http.get("/api/v1/profiles", () =>
        HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 }),
      ),
    );
    renderScreens({ "/": BenchCard }, "/");
    expect(await screen.findByText(/Your profile could not be loaded/)).toBeTruthy();
  });

  it("adds the work status only after the person ticks it, and copies the card", async () => {
    profileApi();
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    renderScreens({ "/": BenchCard }, "/");
    const card = await screen.findByRole("region", { name: "Your bench card" });
    const text = await within(card).findByLabelText<HTMLTextAreaElement>("Card to copy");
    expect(text.value).toContain("Ravi Kumar · Data Engineer");
    expect(text.value).not.toContain("Green card");

    fireEvent.click(within(card).getByLabelText("Show my work status"));
    fireEvent.change(within(card).getByLabelText("Available from"), {
      target: { value: "January 2027" },
    });
    expect(text.value).toContain("Work status: Green card holder");
    expect(text.value).toContain("Available: January 2027");

    fireEvent.click(within(card).getByRole("button", { name: "Copy" }));
    expect(await within(card).findByText("Copied. CareerOS never sends it.")).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(text.value);
  });

  it("asks the person to copy by hand when the browser refuses", async () => {
    profileApi();
    const writeText = vi.fn<(text: string) => Promise<void>>(() =>
      Promise.reject(new Error("denied")),
    );
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    renderScreens({ "/": BenchCard }, "/");
    const card = await screen.findByRole("region", { name: "Your bench card" });
    await within(card).findByText(/Ravi Kumar/, { selector: "textarea" });
    fireEvent.click(within(card).getByRole("button", { name: "Copy" }));
    expect(await within(card).findByText(/Could not copy/)).toBeTruthy();
  });
});
