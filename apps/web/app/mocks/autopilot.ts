import {
  type AutopilotSettingsIn,
  type AutopilotSettingsOut,
  type PauseIn,
  type PrepareOut,
  type RunListOut,
  type RunOut,
  type RunUpdateIn,
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";

// Fictional autopilot settings and runs for the mock API and the tests.
export const SETTINGS: AutopilotSettingsOut = {
  mode: "off",
  daily_cap: 5,
  company_cap: 2,
  max_age_days: 14,
  min_fit: "good",
  tax_terms: [],
  pause_until: null,
  paused: false,
  still_looking_due: false,
};

export function makeRun(overrides: Partial<RunOut> = {}): RunOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000a1",
    state: "ready_for_you",
    reason: "Open the apply link, check the form and submit it yourself.",
    job: {
      id: "0193b0a0-0000-7000-8000-0000000000b1",
      title: "Java Developer",
      company_name: "Example Bank",
      apply_url: "https://jobs.example.com/java/apply",
    },
    version: 1,
    created_at: "2026-12-09T15:00:00Z",
    updated_at: "2026-12-09T15:00:00Z",
    ...overrides,
  };
}

/** What Prepare makes for Ravi: one to apply to, one legal question, one possible scam. */
export const PREPARED: RunOut[] = [
  makeRun(),
  makeRun({
    id: "0193b0a0-0000-7000-8000-0000000000a2",
    state: "needs_you",
    reason:
      "The form may ask about a security clearance. CareerOS never answers legal questions for you: answer them yourself, then submit.",
    job: {
      id: "0193b0a0-0000-7000-8000-0000000000b2",
      title: "Data Engineer",
      company_name: "Lina Labs",
      apply_url: "https://jobs.example.com/data/apply",
    },
  }),
  makeRun({
    id: "0193b0a0-0000-7000-8000-0000000000a3",
    state: "skipped",
    reason:
      "Blocked: possible scam. Asks you to pay a fee to get or start the job. The posting says: “pay a fee of $50”. Check the employer yourself.",
    job: {
      id: "0193b0a0-0000-7000-8000-0000000000b3",
      title: "Easy Remote Assistant",
      company_name: "Quick Cash Jobs",
      apply_url: null,
    },
  }),
];

export function runList(runs: RunOut[], state: string | null): RunListOut {
  const count = (s: RunOut["state"]) => runs.filter((run) => run.state === s).length;
  return {
    items: runs.filter((run) => state === null || run.state === state),
    counts: {
      queued: count("queued"),
      needs_you: count("needs_you"),
      ready_for_you: count("ready_for_you"),
      submitted: count("submitted"),
      failed: count("failed"),
      skipped: count("skipped"),
    },
    next_cursor: null,
  };
}

const today = () => new Date().toISOString().slice(0, 10);

/** Autopilot endpoints that keep everything in memory and answer like the API. */
export function autopilotApi(start: { settings?: AutopilotSettingsOut; runs?: RunOut[] } = {}) {
  let settings = start.settings ?? SETTINGS;
  let runs = start.runs ?? [];
  const keys = new Set<string>();
  // What the screens sent, for the tests: the path, body and headers of every change.
  const sent: { path: string; body: unknown; headers: Headers }[] = [];
  const note = (request: Request, body: unknown) =>
    sent.push({ path: new URL(request.url).pathname, body, headers: request.headers });
  const handlers = [
    http.get("/api/v1/autopilot/settings", () => HttpResponse.json(settings)),
    http.put("/api/v1/autopilot/settings", async ({ request }) => {
      const body = (await request.json()) as AutopilotSettingsIn;
      note(request, body);
      settings = { ...SETTINGS, ...body, paused: (body.pause_until ?? "") >= today() };
      return HttpResponse.json(settings);
    }),
    http.post("/api/v1/autopilot/pause", async ({ request }) => {
      const { until } = (await request.json()) as PauseIn;
      note(request, { until });
      settings = { ...settings, pause_until: until, paused: (until ?? "") >= today() };
      return HttpResponse.json(settings);
    }),
    http.post("/api/v1/autopilot/runs/prepare", ({ request }) => {
      const key = request.headers.get("Idempotency-Key") ?? "";
      note(request, null);
      let answer: PrepareOut;
      if (settings.mode === "off") {
        answer = {
          items: [],
          stopped: "off",
          message: "Autopilot is off. Turn on Careful mode to prepare a list.",
        };
      } else if (settings.paused) {
        answer = {
          items: [],
          stopped: "paused",
          message: `Autopilot is paused until ${settings.pause_until}. Nothing new is prepared.`,
        };
      } else if (keys.has(key) || runs.length > 0) {
        answer = { items: [], stopped: null, message: "No new jobs fit your rules today." };
      } else {
        keys.add(key);
        runs = PREPARED;
        answer = {
          items: runs,
          stopped: null,
          message: "Prepared 2 jobs for you. Skipped 1 for your safety.",
        };
      }
      return HttpResponse.json(answer);
    }),
    http.get("/api/v1/autopilot/runs", ({ request }) =>
      HttpResponse.json(runList(runs, new URL(request.url).searchParams.get("state"))),
    ),
    http.patch("/api/v1/autopilot/runs/:id", async ({ request, params }) => {
      const current = runs.find((run) => run.id === params.id);
      if (!current)
        return HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
      if (request.headers.get("If-Match") !== `"${current.version}"`)
        return HttpResponse.json({ error: { code: "conflict", message: "" } }, { status: 409 });
      const body = (await request.json()) as RunUpdateIn;
      note(request, body);
      const { state, reason } = body;
      const words =
        state === "submitted"
          ? "You applied and marked it submitted."
          : reason
            ? `Skipped by you: ${reason}`
            : "Skipped by you.";
      const next = { ...current, state, reason: words, version: current.version + 1 };
      runs = runs.map((run) => (run.id === current.id ? next : run));
      return HttpResponse.json(next);
    }),
  ];
  return { handlers, sent };
}
