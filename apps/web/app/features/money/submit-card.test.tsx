import type { AnswerOut, PreferencesOutput } from "@careeros/api-client";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CONTACT, PREFERENCES, PROFILE } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import { MoneyPage } from "./money-page";

function answer(key: string, value: string): AnswerOut {
  return {
    key,
    kind: "text",
    legal: false,
    answer: value,
    question_text_example: null,
    source: "user",
    version: 1,
    updated_at: "2026-12-08T09:00:00Z",
  };
}

function person(preferences: PreferencesOutput = PREFERENCES) {
  server.use(
    http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
    http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(preferences)),
    http.get(`/api/v1/profiles/${PROFILE.id}/contact`, () => HttpResponse.json(CONTACT)),
    http.get(`/api/v1/profiles/${PROFILE.id}/answers`, () =>
      HttpResponse.json({
        items: [answer("start_date", "2 weeks after an offer"), answer("notice_period", "2 weeks")],
      }),
    ),
  );
}

function open() {
  return renderScreens({ "/money": MoneyPage }, "/money?tab=card");
}

const card = () => screen.getByRole("region", { name: "Your submit card" }).textContent ?? "";

afterEach(() => vi.unstubAllGlobals());

describe("Submit card", () => {
  it("builds the card only from what the person entered", async () => {
    person({
      ...PREFERENCES,
      rate_floors: [
        { tax_term: "c2c", amount: "65", currency: "USD", period: "hour" },
        { tax_term: "w2", amount: "55.50", currency: "USD", period: "hour" },
      ],
    });
    open();

    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    expect(card()).toContain("Data Engineer · 8 years of experience");
    expect(card()).toContain("Austin, TX");
    // The floor is the lowest pay the person accepts: it is never on the card by itself.
    expect(card()).not.toContain("Rate");
    expect(card()).not.toContain("$65");
    expect(card()).toContain("Available: 2 weeks after an offer");
    expect(card()).toContain("Notice: 2 weeks");
    expect(card()).toContain("Top skills: Python, Spark");
    expect(card()).not.toContain("Work status");
    expect(screen.queryByRole("checkbox", { name: /work status/ })).toBeNull();
  });

  it("shows a rate only after the person turns it on, starting from the floor they can raise", async () => {
    person({
      ...PREFERENCES,
      rate_floors: [
        { tax_term: "c2c", amount: "65", currency: "USD", period: "hour" },
        { tax_term: "w2", amount: "55.50", currency: "USD", period: "hour" },
      ],
    });
    open();
    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    const tick = screen.getByRole("checkbox", { name: "Show a rate on this card" });
    expect((tick as HTMLInputElement).checked).toBe(false);
    expect(screen.queryByRole("textbox", { name: /rate/ })).toBeNull();

    fireEvent.click(tick);
    const c2c = screen.getByRole<HTMLInputElement>("textbox", { name: "C2C rate (USD per hour)" });
    expect(c2c.value).toBe("65");
    expect(card()).toContain("Rate: $65/hr C2C · $55.50/hr W2");

    fireEvent.change(c2c, { target: { value: "80" } });
    expect(card()).toContain("Rate: $80/hr C2C · $55.50/hr W2");

    fireEvent.change(c2c, { target: { value: "eighty" } });
    expect(card()).toContain("Rate: $55.50/hr W2");
    expect(screen.getByText("Enter an amount like 85 or 85.50.")).toBeTruthy();
    expect(c2c.getAttribute("aria-invalid")).toBe("true");
  });

  it("shows the work status only after the person turns it on", async () => {
    person({ ...PREFERENCES, work_status: "green_card", work_status_consent: true });
    open();

    await waitFor(() => expect(card()).toContain("Ravi Kumar"));
    expect(card()).not.toContain("Green card holder");
    const box = screen.getByRole("checkbox", { name: "Show my work status on this card" });
    expect((box as HTMLInputElement).checked).toBe(false);

    fireEvent.click(box);

    expect(card()).toContain("Work status: Green card holder");
  });

  it("copies exactly the card text and sends nothing", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    person();
    open();
    await waitFor(() => expect(card()).toContain("Ravi Kumar"));

    fireEvent.click(screen.getByRole("button", { name: "Copy card" }));

    expect(await screen.findByText("Copied. Paste it into your message.")).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(card());
  });

  it("asks for a profile when there is none", async () => {
    server.use(http.get("/api/v1/profiles", () => HttpResponse.json([])));
    open();

    const link = await screen.findByRole("link", { name: "Fill in your profile" });
    expect(link.getAttribute("href")).toBe("/me");
  });
});
