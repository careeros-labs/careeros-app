import type {
  ApplicationJobOut,
  InterviewOut,
  RoundIn,
  RoundOut,
  RoundUpdateIn,
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";

// Fictional interview rounds for the mock API and the tests.
export function makeRound(overrides: Partial<RoundOut> = {}): RoundOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000e1",
    application_id: "0193b0a0-0000-7000-8000-0000000000f1",
    round_type: "client_technical",
    format: "video",
    starts_at: "2027-03-16T15:00:00Z",
    ends_at: "2027-03-16T16:00:00Z",
    other_tz: "America/New_York",
    outcome: "pending",
    with_whom: "Lina",
    location: null,
    meeting_link: "https://meet.example.com/abc",
    notes: "Ask about the team.",
    created_at: "2027-03-01T09:00:00Z",
    updated_at: "2027-03-01T09:00:00Z",
    version: 1,
    ...overrides,
  };
}

const HOUR = 3_600_000;
const HALF_HOUR = HOUR / 2;
const conflict = () =>
  HttpResponse.json({ error: { code: "conflict", message: "" } }, { status: 409 });
const notFound = () =>
  HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });

/**
 * Round endpoints that keep rounds in memory and behave like the API: the same type at the same
 * moment is one round (200), and a change needs the version that was loaded (else 409).
 */
export function roundsApi(jobOf: (applicationId: string) => ApplicationJobOut | undefined) {
  const rounds: RoundOut[] = [];
  const created: RoundIn[] = [];
  const ending = (round: RoundOut) =>
    new Date(round.ends_at ?? new Date(round.starts_at).getTime() + HOUR).getTime();
  const overlaps = (a: RoundOut, b: RoundOut, margin: number) =>
    Date.parse(b.starts_at) < ending(a) + margin && Date.parse(a.starts_at) < ending(b) + margin;
  const others = (round: RoundOut, keep: (o: RoundOut) => boolean) =>
    rounds
      .filter((o) => o.id !== round.id && keep(o))
      .flatMap((o) => {
        const job = jobOf(o.application_id);
        return job ? [{ ...o, job }] : [];
      });
  // Like the API: other rounds whose times overlap (touching ones do not), and other rounds
  // less than 30 minutes away that do not overlap.
  const withClashes = (round: RoundOut): RoundOut => ({
    ...round,
    clashes: others(round, (o) => overlaps(round, o, 0)),
    too_close: others(round, (o) => !overlaps(round, o, 0) && overlaps(round, o, HALF_HOUR)),
  });
  const handlers = [
    http.get("/api/v1/applications/:id/rounds", ({ params }) =>
      HttpResponse.json({
        items: rounds
          .filter((r) => r.application_id === params.id)
          .sort((a, b) => a.starts_at.localeCompare(b.starts_at))
          .map(withClashes),
      }),
    ),
    http.post("/api/v1/applications/:id/rounds", async ({ request, params }) => {
      const body = (await request.json()) as RoundIn;
      created.push(body);
      const same = rounds.find(
        (r) =>
          r.application_id === params.id &&
          r.round_type === body.round_type &&
          Date.parse(r.starts_at) === Date.parse(body.starts_at),
      );
      if (same) return HttpResponse.json(same);
      const now = new Date().toISOString();
      const round = makeRound({
        ...body,
        id: crypto.randomUUID(),
        application_id: String(params.id),
        created_at: now,
        updated_at: now,
        version: 1,
      });
      rounds.push(round);
      return HttpResponse.json(round, { status: 201 });
    }),
    http.patch("/api/v1/rounds/:id", async ({ request, params }) => {
      const at = rounds.findIndex((r) => r.id === params.id);
      const current = rounds[at];
      if (!current) return notFound();
      if (request.headers.get("If-Match") !== `"${current.version}"`) return conflict();
      const body = (await request.json()) as RoundUpdateIn;
      const next = { ...current, ...body, version: current.version + 1 } as RoundOut;
      rounds[at] = next;
      return HttpResponse.json(next);
    }),
    http.delete("/api/v1/rounds/:id", ({ request, params }) => {
      const at = rounds.findIndex((r) => r.id === params.id);
      const current = rounds[at];
      if (!current) return notFound();
      if (request.headers.get("If-Match") !== `"${current.version}"`) return conflict();
      rounds.splice(at, 1);
      return new HttpResponse(null, { status: 204 });
    }),
    http.get("/api/v1/interviews", ({ request }) => {
      const upcoming = new URL(request.url).searchParams.get("upcoming") !== "false";
      const now = Date.now();
      const items: InterviewOut[] = rounds
        .filter((r) => ending(r) > now === upcoming)
        .sort((a, b) => (upcoming ? 1 : -1) * a.starts_at.localeCompare(b.starts_at))
        .flatMap((r) => {
          const job = jobOf(r.application_id);
          return job ? [{ ...withClashes(r), job }] : [];
        });
      return HttpResponse.json({ items });
    }),
  ];
  return { handlers, rounds, created };
}
