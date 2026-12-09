import type {
  ApplicationOut,
  BriefingOut,
  CallIn,
  CallOut,
  PromiseOut,
  PromiseUpdateIn,
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";

// Fictional calls for the mock API and the tests.
export function makeCall(overrides: Partial<CallOut> = {}): CallOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000b1",
    contact_id: "0193b0a0-0000-7000-8000-0000000000c1",
    called_at: "2026-12-08T16:00:00Z",
    notes: "End client is Example Bank.",
    told_rate: "$70/hr C2C",
    told_availability: "2 weeks notice",
    rtr_given: true,
    applications: [],
    promises: [],
    created_at: "2026-12-08T16:30:00Z",
    version: 1,
    ...overrides,
  };
}

const conflict = () =>
  HttpResponse.json({ error: { code: "conflict", message: "" } }, { status: 409 });
const notFound = () =>
  HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });

/** The newest value said, and the last different one before it, like the API. */
function told(calls: CallOut[], field: "told_rate" | "told_availability") {
  const said = calls.filter((c) => c[field]);
  const [last] = said;
  if (!last?.[field]) return null;
  const value = last[field];
  const before = said.find((c) => c[field]?.toLowerCase() !== value.toLowerCase())?.[field];
  return { value, called_at: last.called_at, before: before ?? null };
}

/**
 * Call desk endpoints that keep calls in memory and behave like the API. `applicationOf` gives an
 * application with its stage; `linked` the applications linked to a contact.
 */
export function callsApi(
  applicationOf: (id: string) => ApplicationOut | undefined,
  linked: (contactId: string) => string[] = () => [],
) {
  const calls: CallOut[] = [];
  const sent: CallIn[] = [];
  const keys: (string | null)[] = [];
  const byKey = new Map<string, CallOut>();
  const of = (contactId: string) =>
    calls
      .filter((c) => c.contact_id === contactId)
      .sort((a, b) => b.called_at.localeCompare(a.called_at));
  const promises = () => calls.flatMap((c) => c.promises);
  const handlers = [
    http.post("/api/v1/contacts/:id/calls", async ({ request, params }) => {
      const body = (await request.json()) as CallIn;
      const key = request.headers.get("Idempotency-Key");
      keys.push(key);
      const seen = key ? byKey.get(key) : undefined;
      if (seen) return HttpResponse.json(seen, { headers: { "Idempotent-Replayed": "true" } });
      sent.push(body);
      const id = crypto.randomUUID();
      const now = new Date().toISOString();
      const call = makeCall({
        ...body,
        id,
        contact_id: String(params.id),
        applications: (body.application_ids ?? []).flatMap((appId) => {
          const app = applicationOf(appId);
          return app ? [{ application_id: appId, job: app.job }] : [];
        }),
        promises: (body.promises ?? []).map((p): PromiseOut => ({
          id: crypto.randomUUID(),
          call_id: id,
          who_owes: p.who_owes,
          text: p.text,
          due_on: p.due_on ?? null,
          done_at: null,
          created_at: now,
          version: 1,
        })),
        created_at: now,
      });
      calls.push(call);
      if (key) byKey.set(key, call);
      return HttpResponse.json(call, { status: 201 });
    }),
    http.get("/api/v1/contacts/:id/calls", ({ params }) =>
      HttpResponse.json({ items: of(String(params.id)) }),
    ),
    http.get("/api/v1/contacts/:id/briefing", ({ params }) => {
      const mine = of(String(params.id));
      const ids = [
        ...new Set([
          ...linked(String(params.id)),
          ...mine.flatMap((c) => c.applications.map((a) => a.application_id)),
        ]),
      ];
      const briefing: BriefingOut = {
        applications: ids.flatMap((id) => applicationOf(id) ?? []),
        last_call: mine[0] ?? null,
        open_promises: mine.flatMap((c) => c.promises).filter((p) => !p.done_at),
        told: { rate: told(mine, "told_rate"), availability: told(mine, "told_availability") },
      };
      return HttpResponse.json(briefing);
    }),
    http.patch("/api/v1/promises/:id", async ({ request, params }) => {
      const promise = promises().find((p) => p.id === params.id);
      if (!promise) return notFound();
      if (request.headers.get("If-Match") !== `"${promise.version}"`) return conflict();
      const body = (await request.json()) as PromiseUpdateIn;
      promise.done_at = body.done ? new Date().toISOString() : null;
      promise.version += 1;
      return HttpResponse.json(promise);
    }),
    http.delete("/api/v1/calls/:id", ({ request, params }) => {
      const at = calls.findIndex((c) => c.id === params.id);
      const current = calls[at];
      if (!current) return notFound();
      if (request.headers.get("If-Match") !== `"${current.version}"`) return conflict();
      calls.splice(at, 1);
      return new HttpResponse(null, { status: 204 });
    }),
  ];
  return { handlers, calls, sent, keys };
}
