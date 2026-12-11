import type { InsightsOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { autopilotApi } from "../mocks/autopilot";
import { EMPTY_INSIGHTS, INSIGHTS } from "../mocks/insights";
import { renderScreens, server } from "../mocks/test-server";
import { NO_RHYTHM } from "../mocks/weeks";
import Autopilot from "./autopilot";

/** Answers with the fixture for the days asked; returns the days asked, in order. */
function api({ status = 200, answer = (days: 7 | 30 | 90) => INSIGHTS[days] } = {}) {
  const asked: string[] = [];
  server.use(
    http.get("/api/v1/insights", ({ request }) => {
      const days = new URL(request.url).searchParams.get("days") ?? "30";
      asked.push(days);
      return status === 200
        ? HttpResponse.json<InsightsOut>(answer(Number(days) as 7 | 30 | 90))
        : HttpResponse.json({ error: { code: "x", message: "" } }, { status });
    }),
  );
  return asked;
}

function open(path = "/autopilot") {
  return renderScreens({ "/autopilot": Autopilot }, path);
}

/** The value shown for one rate, found by its label. */
function rate(label: string) {
  const term = screen.getByText(label, { selector: "dt" });
  return term.nextElementSibling as HTMLElement;
}

describe("Weekly review", () => {
  it("opens on the weekly review for the last 30 days, with the stages as a list", async () => {
    const asked = api();
    open();

    expect(screen.getByRole("button", { name: "Weekly review" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
    const stages = await screen.findByRole("list", { name: "Where your applications are now" });
    expect([...stages.children].map((li) => li.textContent)).toEqual([
      "Applied10",
      "Screening3",
      "Interview4",
      "Offer1",
      "Not selected3",
      "No reply2",
    ]);
    expect(screen.getByText("23 applications sent · 12 jobs saved")).toBeTruthy();
    expect(asked).toEqual(["30"]);
  });

  it("never shows a bare percent: small counts say not enough data, with the range in words", async () => {
    api();
    open();

    await screen.findByText("23 applications sent · 12 jobs saved");
    const reply = rate("Got a reply");
    expect(reply.firstElementChild?.textContent).toBe("Not enough data yet (9 of 23)");
    expect(within(reply).getByText(/95% sure/).textContent).toBe(
      "We are 95% sure the real rate is between 22% and 59%.",
    );
    expect(rate("Replied within 14 days").textContent).toBe("Not enough data yet (3 of 4)");
    expect(screen.getByText(/Typical wait for a first reply/).textContent).toBe(
      "Typical wait for a first reply: not enough data yet (4 replies).",
    );
  });

  it("shows a percent only with its range and its base", async () => {
    api();
    open("/autopilot?days=90");

    await screen.findByText("64 applications sent · 40 jobs saved");
    const reply = rate("Got a reply");
    expect(reply.firstElementChild?.textContent).toBe("39% (28-51%) · 25 of 64");
    expect(screen.queryByText("39%")).toBeNull();
    expect(screen.getByText(/Typical wait for a first reply/).textContent).toBe(
      "Typical wait for a first reply: 6 days (half of 25 replies came in 6 days or less).",
    );
  });

  it("switches between 7, 30 and 90 days and keeps the choice in the address", async () => {
    const asked = api();
    open();
    await screen.findByText("23 applications sent · 12 jobs saved");

    fireEvent.click(screen.getByRole("button", { name: "7 days" }));
    expect(await screen.findByText("3 applications sent · 2 jobs saved")).toBeTruthy();
    expect(screen.getByRole("button", { name: "7 days" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
    expect(screen.getByRole("status", { name: "Address" }).textContent).toBe("/autopilot?days=7");
    expect(asked).toEqual(["30", "7"]);
  });

  it("says what to do when there is nothing to count yet", async () => {
    api({ answer: () => EMPTY_INSIGHTS });
    open();

    expect(await screen.findByText("No applications in the last 30 days yet.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Find jobs" }).getAttribute("href")).toBe("/jobs");
  });

  it("says plainly when the numbers could not be loaded, and tries again", async () => {
    api({ status: 500 });
    open();

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Your numbers could not be loaded.",
    );
    api();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("23 applications sent · 12 jobs saved")).toBeTruthy();
  });

  it("has an Autopilot runs tab with today's list and the settings", async () => {
    api();
    server.use(...autopilotApi().handlers);
    open();

    fireEvent.click(screen.getByRole("button", { name: "Autopilot runs" }));
    expect(await screen.findByRole("button", { name: "Prepare today's list" })).toBeTruthy();
    expect(await screen.findByRole("button", { name: "Save settings" })).toBeTruthy();
    expect(screen.getByRole("status", { name: "Address" }).textContent).toBe("/autopilot?tab=runs");
  });

  it("Done saves this week as reviewed, using the week the server calls current", async () => {
    api();
    const posted: string[] = [];
    server.use(
      http.post("/api/v1/weeks/:week/reviewed", ({ params }) => {
        posted.push(String(params.week));
        return HttpResponse.json({
          ...NO_RHYTHM,
          weeks: [...NO_RHYTHM.weeks.slice(0, 3), { week_start: "2026-12-14", state: "reviewed" }],
          reviewed: 1,
          counted: 1,
          text: "1 of 1 weeks reviewed",
        });
      }),
    );
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Done with this week's review" }));
    await waitFor(() => expect(posted).toEqual(["2026-12-14"]));
  });
});
