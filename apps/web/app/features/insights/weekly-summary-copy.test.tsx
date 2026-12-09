import type { InsightsOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EMPTY_INSIGHTS, INSIGHTS } from "../../mocks/insights";
import { renderScreens, server } from "../../mocks/test-server";
import Autopilot from "../../routes/autopilot";

const SUMMARY =
  "My job search this week: 2 applications sent so far (last week: 6).\n" +
  "In the last 30 days: 23 applications sent, 9 got a reply, 5 got an interview.";

function answer(body: InsightsOut) {
  server.use(http.get("/api/v1/insights", () => HttpResponse.json(body)));
}

function clipboard(writeText: (text: string) => Promise<void>) {
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
}

async function summaryBox() {
  const panel = await screen.findByRole("region", { name: "Weekly summary for a friend" });
  return {
    panel,
    box: await within(panel).findByRole<HTMLTextAreaElement>("textbox", {
      name: /Your weekly summary/,
    }),
  };
}

afterEach(() => vi.restoreAllMocks());

describe("Weekly summary for a friend", () => {
  it("builds plain counts from the weekly review numbers and copies them on a click", async () => {
    answer(INSIGHTS[30]);
    const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue(undefined);
    clipboard(writeText);
    renderScreens({ "/autopilot": Autopilot }, "/autopilot");

    const { panel, box } = await summaryBox();
    expect(box.value).toBe(SUMMARY);
    expect(box.readOnly).toBe(true);
    expect(box.value).not.toContain("%");
    expect(within(panel).getByText(/Nothing is sent/)).toBeTruthy();
    expect(writeText).not.toHaveBeenCalled();

    fireEvent.click(within(panel).getByRole("button", { name: "Copy weekly summary" }));

    await waitFor(() => expect(writeText).toHaveBeenCalledWith(SUMMARY));
    expect(await within(panel).findByText("Copied")).toBeTruthy();
  });

  it("says one application, not one applications", async () => {
    answer({
      ...INSIGHTS[7],
      applied: 1,
      applied_to_reply: { ...INSIGHTS[7].applied_to_reply, numerator: 1, denominator: 1 },
      applied_to_interview: { ...INSIGHTS[7].applied_to_interview, numerator: 1, denominator: 1 },
      days: 30,
      weekly: [
        { week_start: "2026-11-30", applied: 1 },
        { week_start: "2026-12-07", applied: 0 },
      ],
    });
    renderScreens({ "/autopilot": Autopilot }, "/autopilot");

    const { box } = await summaryBox();
    expect(box.value).toBe(
      "My job search this week: 0 applications sent so far (last week: 1).\n" +
        "In the last 30 days: 1 application sent, 1 got a reply, 1 got an interview.",
    );
  });

  it("selects the text to copy by hand when the browser will not copy", async () => {
    answer(INSIGHTS[30]);
    clipboard(vi.fn<(text: string) => Promise<void>>().mockRejectedValue(new Error("denied")));
    renderScreens({ "/autopilot": Autopilot }, "/autopilot");

    const { panel, box } = await summaryBox();
    fireEvent.click(within(panel).getByRole("button", { name: "Copy weekly summary" }));

    expect(
      await within(panel).findByText("Could not copy. The text is selected: copy it yourself."),
    ).toBeTruthy();
    expect(document.activeElement).toBe(box);
    expect(box.selectionStart).toBe(0);
    expect(box.selectionEnd).toBe(SUMMARY.length);
  });

  it("shows nothing when no application was sent in the period", async () => {
    answer(EMPTY_INSIGHTS);
    renderScreens({ "/autopilot": Autopilot }, "/autopilot");

    expect(await screen.findByText("No applications in the last 30 days yet.")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Weekly summary for a friend" })).toBeNull();
  });
});
