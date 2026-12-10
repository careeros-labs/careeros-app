import type { FindableIn, WeeklyPlanIn, WeeklyPlanOut } from "@careeros/api-client";

// Fictional plan answers for the mock API and the tests. The sentences are what the API writes.
export function makePlan(overrides: Partial<WeeklyPlanOut> = {}): WeeklyPlanOut {
  return {
    time_zone: "America/Chicago",
    week: {
      week_start: "2026-12-07",
      applications_target: null,
      messages_target: null,
      applied: 1,
      replies: 0,
      interviews: 0,
    },
    day: {
      day: "2026-12-09",
      minutes: null,
      tasks: [],
      applied: 1,
      summary: "Today: 1 application sent.",
    },
    findable: { due: true, last_done_at: null, snoozed_until: null },
    rejection_line:
      "Silence and rejections are normal. Of the 4 applications you sent in the last 30 days, 3 have no reply yet and 1 ended in a rejection.",
    weekly_summary:
      "My job search, week of 7 Dec: I sent 1 application and got 0 replies and 0 interviews.",
    ...overrides,
  };
}

/** A plan kept in memory, like the API keeps one per person: a PUT replaces it. */
export function planApi(start: WeeklyPlanOut = makePlan()) {
  let plan = start;
  return {
    get: () => plan,
    put(body: WeeklyPlanIn) {
      const tasks = (body.tasks ?? []).map((t) => ({ text: t.text.trim(), done: t.done ?? false }));
      const done = tasks.filter((t) => t.done).length;
      const sent = `${plan.day.applied} application${plan.day.applied === 1 ? "" : "s"} sent`;
      plan = {
        ...plan,
        week: {
          ...plan.week,
          applications_target: body.applications_target ?? null,
          messages_target: body.messages_target ?? null,
        },
        day: {
          ...plan.day,
          minutes: body.day_minutes ?? null,
          tasks,
          summary: tasks.length
            ? `Today: ${done} of ${tasks.length} planned task${tasks.length === 1 ? "" : "s"} done and ${sent}.`
            : `Today: ${sent}.`,
        },
      };
      return plan;
    },
    findable(body: FindableIn) {
      const now = "2026-12-09T15:00:00Z";
      const findable =
        body.action === "done"
          ? { due: false, last_done_at: now, snoozed_until: null }
          : { ...plan.findable, due: false, snoozed_until: "2026-12-16T15:00:00Z" };
      plan = { ...plan, findable };
      return plan;
    },
  };
}
