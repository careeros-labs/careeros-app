import type { EventIn, FollowUpOut, TimelineEventOut } from "@careeros/api-client";
import { HttpResponse, http } from "msw";

// Fictional timeline rows and follow-ups for the mock API and the tests.
export function makeEvent(overrides: Partial<TimelineEventOut> = {}): TimelineEventOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000d1",
    type: "note",
    at: "2026-12-08T10:00:00Z",
    actor: "user",
    note: null,
    remind_on: null,
    round_id: null,
    reason: null,
    from_stage: null,
    to_stage: null,
    ...overrides,
  };
}

export function makeFollowUp(overrides: Partial<FollowUpOut> = {}): FollowUpOut {
  return {
    application_id: "0193b0a0-0000-7000-8000-0000000000f1",
    stage: "applied",
    reason: "follow_up",
    due_on: "2026-12-08",
    last_activity_at: "2026-12-01T09:00:00Z",
    job: {
      id: "0193b0a0-0000-7000-8000-00000000a001",
      title: "Senior Data Engineer",
      company_name: "Acme Analytics",
      workplace: "remote",
    },
    ...overrides,
  };
}

/**
 * Timeline endpoints that keep rows in memory and behave like the API: newest first, and the same
 * Idempotency-Key again gives back the first row instead of adding a second one.
 */
export function timelineApi() {
  const events = new Map<string, TimelineEventOut[]>();
  const byKey = new Map<string, TimelineEventOut>();
  const posted: { body: EventIn; key: string | null }[] = [];
  const add = (applicationId: string, event: TimelineEventOut) =>
    events.set(applicationId, [...(events.get(applicationId) ?? []), event]);
  const handlers = [
    http.get("/api/v1/applications/:id/timeline", ({ params }) =>
      HttpResponse.json({
        items: [...(events.get(String(params.id)) ?? [])].sort((a, b) => b.at.localeCompare(a.at)),
      }),
    ),
    http.post("/api/v1/applications/:id/events", async ({ request, params }) => {
      const body = (await request.json()) as EventIn;
      const key = request.headers.get("Idempotency-Key");
      posted.push({ body, key });
      const seen = key ? byKey.get(key) : undefined;
      if (seen) return HttpResponse.json(seen, { headers: { "Idempotent-Replayed": "true" } });
      const event = makeEvent({
        id: crypto.randomUUID(),
        type: body.type,
        note: body.note ?? null,
        remind_on: body.remind_on ?? null,
        at: new Date().toISOString(),
      });
      if (key) byKey.set(key, event);
      add(String(params.id), event);
      return HttpResponse.json(event, { status: 201 });
    }),
  ];
  return { handlers, events, posted, add };
}
