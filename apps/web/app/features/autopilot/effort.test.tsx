import { act, fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { ActiveMinutePing, EffortLine } from "./effort";

const effort = (over: object) => ({
  today_minutes: 4,
  week_minutes: 31,
  long_days: 0,
  suggest_fewer: false,
  goal_minutes: 10,
  ...over,
});

describe("Time in CareerOS (NFR-12)", () => {
  afterEach(() => vi.useRealTimers());

  it("shows today and this week, and suggests fewer after long days", async () => {
    server.use(http.get("/api/v1/autopilot/effort", () => HttpResponse.json(effort({}))));
    renderScreens({ "/": EffortLine }, "/");
    expect(await screen.findByText("About 4 min today · 31 min this week")).toBeTruthy();
    expect(screen.queryByText(/Fewer job lanes/)).toBeNull();

    server.use(
      http.get("/api/v1/autopilot/effort", () =>
        HttpResponse.json(effort({ long_days: 5, suggest_fewer: true })),
      ),
    );
    renderScreens({ "/": EffortLine }, "/");
    expect(await screen.findByText(/on 5 of the last 7 days. Fewer job lanes/)).toBeTruthy();
  });

  it("counts a minute only after the person did something", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    let pings = 0;
    server.use(
      http.post("/api/v1/autopilot/effort/minute", () => {
        pings += 1;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    renderScreens({ "/": ActiveMinutePing }, "/");
    await act(async () => vi.advanceTimersByTime(60_000)); // open tab, no use: nothing sent
    fireEvent.keyDown(window);
    await act(async () => vi.advanceTimersByTime(60_000));
    await vi.waitFor(() => expect(pings).toBe(1));
    await act(async () => vi.advanceTimersByTime(60_000)); // idle again
    expect(pings).toBe(1);
  });
});
