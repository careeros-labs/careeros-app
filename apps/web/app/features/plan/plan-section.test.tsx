import type { FindableIn, WeeklyPlanIn, WeeklyPlanOut, TodayOut } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, delay, http } from "msw";
import { describe, expect, it, vi } from "vitest";

import { makePlan, planApi } from "../../mocks/plan";
import { renderScreens, server } from "../../mocks/test-server";
import { makeToday, makeTodayApplication } from "../../mocks/today";
import { PlanSection } from "./plan-section";

function api(start: WeeklyPlanOut = makePlan(), { failWrites = false } = {}) {
  const plan = planApi(start);
  const sent: { puts: WeeklyPlanIn[]; findable: FindableIn[]; tz: string[] } = {
    puts: [],
    findable: [],
    tz: [],
  };
  server.use(
    http.get("/api/v1/plan", ({ request }) => {
      sent.tz.push(new URL(request.url).searchParams.get("tz") ?? "");
      return HttpResponse.json(plan.get());
    }),
    http.put("/api/v1/plan", async ({ request }) => {
      const body = (await request.json()) as WeeklyPlanIn;
      sent.puts.push(body);
      if (failWrites)
        return HttpResponse.json({ error: { code: "x", message: "" } }, { status: 500 });
      return HttpResponse.json(plan.put(body));
    }),
    http.post("/api/v1/plan/findable", async ({ request }) => {
      const body = (await request.json()) as FindableIn;
      sent.findable.push(body);
      return HttpResponse.json(plan.findable(body));
    }),
    http.get("/api/v1/today", () =>
      HttpResponse.json<TodayOut>(makeToday({ follow_ups_due: [makeTodayApplication()] })),
    ),
  );
  return sent;
}

function open() {
  return renderScreens({ "/": PlanSection }, "/");
}

const FOLLOW_UP =
  "Send Acme Analytics a short note: you applied 12 days ago and are still interested.";

describe("Your plan", () => {
  it("says it is loading, then shows the week against real counts in your time zone", async () => {
    server.use(
      http.get("/api/v1/plan", async () => {
        await delay(50);
        return HttpResponse.json(makePlan());
      }),
      http.get("/api/v1/today", () => HttpResponse.json(makeToday())),
    );
    open();
    expect(screen.getByText("Loading your plan…")).toBeTruthy();
    expect(
      await screen.findByText("1 application sent this week. No weekly target yet."),
    ).toBeTruthy();
  });

  it("sends your time zone, so the week starts on your Monday", async () => {
    const sent = api();
    open();
    await screen.findByText("1 application sent this week. No weekly target yet.");
    expect(sent.tz).toEqual([Intl.DateTimeFormat().resolvedOptions().timeZone]);
  });

  it("explains a load error and tries again", async () => {
    server.use(
      http.get("/api/v1/plan", () =>
        HttpResponse.json({ error: { code: "x", message: "" } }, { status: 500 }),
      ),
    );
    open();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Your plan could not be loaded.");
    api();
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByText("1 application sent this week. No weekly target yet."),
    ).toBeTruthy();
  });

  it("saves weekly targets and a time budget, then shows plan against actual", async () => {
    const sent = api();
    open();
    fireEvent.change(await screen.findByLabelText("Applications this week"), {
      target: { value: "10" },
    });
    fireEvent.change(screen.getByLabelText("Messages this week"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("Time per day"), { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
    expect(await screen.findByText("1 of 10 applications sent this week.")).toBeTruthy();
    expect(screen.getByText(/5 messages planned/)).toBeTruthy();
    expect(sent.puts).toEqual([
      { applications_target: 10, messages_target: 5, day_minutes: 60, tasks: [] },
    ]);
  });

  it("adds tasks (yours or a follow-up from Today), ticks them off and sums up the day", async () => {
    const sent = api();
    open();
    fireEvent.change(await screen.findByLabelText("New task"), {
      target: { value: "Tailor the Example Bank resume" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add task" }));
    await screen.findByRole("checkbox", { name: "Tailor the Example Bank resume" });
    fireEvent.click(screen.getByRole("button", { name: `Add: ${FOLLOW_UP}` }));
    const followUp = await screen.findByRole("checkbox", { name: FOLLOW_UP });
    expect(screen.queryByRole("button", { name: `Add: ${FOLLOW_UP}` })).toBeNull();
    fireEvent.click(followUp);
    expect(
      await screen.findByText("Today: 1 of 2 planned tasks done and 1 application sent."),
    ).toBeTruthy();
    expect(sent.puts.at(-1)?.tasks).toEqual([
      { text: "Tailor the Example Bank resume", done: false },
      { text: FOLLOW_UP, done: true },
    ]);
  });

  it("stops at 5 tasks", async () => {
    const tasks = ["One", "Two", "Three", "Four", "Five"].map((text) => ({ text, done: false }));
    api(makePlan({ day: { ...makePlan().day, tasks } }));
    open();
    await screen.findByRole("checkbox", { name: "Five" });
    expect(screen.getByRole("button", { name: "Add task" })).toHaveProperty("disabled", true);
    expect(screen.getByText("5 tasks is the most for one day.")).toBeTruthy();
  });

  it("reminds you to be findable, and you can mark it done or snooze it", async () => {
    const sent = api();
    open();
    const reminder = await screen.findByRole("region", { name: "Be findable" });
    fireEvent.click(within(reminder).getByRole("button", { name: "Remind me in 7 days" }));
    await screen.findByText("1 application sent this week. No weekly target yet.");
    expect(await screen.findByText(/Next profile reminder after/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Be findable" })).toBeNull();
    expect(sent.findable).toEqual([{ action: "snooze" }]);
  });

  it("marks the profile refresh as done", async () => {
    const sent = api();
    open();
    const reminder = await screen.findByRole("region", { name: "Be findable" });
    fireEvent.click(within(reminder).getByRole("button", { name: "I refreshed them" }));
    await vi.waitFor(() =>
      expect(screen.queryByRole("region", { name: "Be findable" })).toBeNull(),
    );
    expect(sent.findable).toEqual([{ action: "done" }]);
  });

  it("shows the calm line about silence and rejections", async () => {
    api();
    open();
    expect(await screen.findByText(/Silence and rejections are normal\. Of the 4/)).toBeTruthy();
  });

  it("copies the weekly summary; nothing is sent", async () => {
    api();
    const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Copy summary" }));
    expect(await screen.findByText("Copied. Paste it in a message to a friend.")).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(makePlan().weekly_summary);
  });

  it("says when copying is not possible", async () => {
    api();
    const writeText = vi
      .fn<(text: string) => Promise<void>>()
      .mockRejectedValue(new Error("blocked"));
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Copy summary" }));
    expect(await screen.findByText("Could not copy. Select the text and copy it.")).toBeTruthy();
  });

  it("says when saving fails and keeps what was shown", async () => {
    api(makePlan(), { failWrites: true });
    open();
    fireEvent.change(await screen.findByLabelText("New task"), { target: { value: "Apply" } });
    fireEvent.click(screen.getByRole("button", { name: "Add task" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Could not save your plan. Try again.",
    );
    expect(screen.queryByRole("checkbox", { name: "Apply" })).toBeNull();
  });
});
