import {
  type AutopilotSettingsIn,
  type AutopilotSettingsOut,
  type PauseIn,
  type PrepareOut,
  type RunListOut,
  type RunOut,
  type RunReviewOut,
  type RunUpdateIn,
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";

import { JOBS } from "./jobs";
import { demoLegal } from "./today";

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
    reason: "Use Open to apply myself, check the form and submit it yourself.",
    job: {
      id: "0193b0a0-0000-7000-8000-0000000000b1",
      title: "Java Developer",
      company_name: "Example Bank",
      apply_url: "https://jobs.example.com/java/apply",
    },
    undoable: false,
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
// What applying would use, for the demo: a made-up resume and the usual answers.
export function reviewOf(run: RunOut): RunReviewOut {
  return {
    run,
    resume: { kind: "newest_upload", id: "0193b0a0-0000-7000-8000-0000000000c1", name: "ravi.pdf" },
    answers: [
      {
        key: "authorized_to_work",
        label: demoLegal.question,
        answer: demoLegal.stale ? null : "Yes",
        source: demoLegal.stale ? "needs_you" : "profile",
        legal: true,
        needs_reconfirm: demoLegal.stale,
      },
      {
        key: "sponsorship",
        label: "Will you now or in the future require visa sponsorship?",
        answer: null,
        source: "needs_you",
        legal: true,
        needs_reconfirm: false,
      },
      {
        key: "desired_rate",
        label: "What is your desired hourly rate?",
        answer: "$80/hr C2C",
        source: "profile",
        legal: false,
        needs_reconfirm: false,
      },
    ],
    if_ignored: "If you do nothing, we will not apply.",
  };
}

export function autopilotApi(start: { settings?: AutopilotSettingsOut; runs?: RunOut[] } = {}) {
  let settings = start.settings ?? SETTINGS;
  let runs = start.runs ?? [];
  const keys = new Set<string>();
  // CO-APP-06 batches: the run ids each Idempotency-Key made, for its Undo.
  const batches = new Map<string, string[]>();
  // Where each run was before the person skipped it, so Undo can put it back.
  const before = new Map<string, Pick<RunOut, "state" | "reason">>();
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
    // shortcut: CO-APP-06 batch for the demo: every known job is prepared, others are skipped;
    // the API also checks safety, "already done", not open to you and the daily cap.
    http.post("/api/v1/autopilot/runs/prepare-selected/preview", async ({ request }) => {
      const { job_ids } = (await request.json()) as { job_ids: string[] };
      const items = job_ids.map((id) => {
        const job = JOBS.find((j) => j.id === id);
        const out = {
          id,
          title: job?.title ?? "A job you cannot open",
          company_name: job?.company?.name ?? null,
          apply_url: job?.apply_url ?? null,
        };
        return job
          ? {
              job: out,
              will: "prepare" as const,
              reason: "Use Open to apply myself, check the form and submit it yourself.",
            }
          : { job: out, will: "skip" as const, reason: "This job is not available to you." };
      });
      const n = items.filter((i) => i.will === "prepare").length;
      return HttpResponse.json({
        items,
        to_type: n,
        stopped: null,
        message: `Type ${n} to prepare ${n}. Nothing is sent: each one waits in your review list.`,
      });
    }),
    http.post("/api/v1/autopilot/runs/prepare-selected", async ({ request }) => {
      const { job_ids } = (await request.json()) as { job_ids: string[] };
      const made = job_ids.flatMap((id) => {
        const job = JOBS.find((j) => j.id === id);
        return job
          ? [
              makeRun({
                id: crypto.randomUUID(),
                job: {
                  id,
                  title: job.title,
                  company_name: job.company?.name ?? null,
                  apply_url: job.apply_url,
                },
              }),
            ]
          : [];
      });
      batches.set(
        request.headers.get("Idempotency-Key") ?? "",
        made.map((r) => r.id),
      );
      runs = [...runs, ...made];
      return HttpResponse.json({
        items: made,
        stopped: null,
        message: `Prepared ${made.length} for you.`,
      });
    }),
    http.post("/api/v1/autopilot/batches/:key/undo", ({ params }) => {
      const ids = new Set(batches.get(String(params.key)) ?? []);
      runs = runs.map((r) =>
        ids.has(r.id) && r.state !== "submitted"
          ? {
              ...r,
              state: "skipped" as const,
              reason: "Skipped by you: the batch was taken back.",
              undoable: true,
            }
          : r,
      );
      return HttpResponse.json({
        items: runs.filter((r) => ids.has(r.id)),
        stopped: null,
        message: `Took back ${ids.size}. Nothing was sent.`,
      });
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
      if (state === "skipped")
        before.set(current.id, { state: current.state, reason: current.reason });
      const undoable = state === "skipped";
      const next = { ...current, state, reason: words, undoable, version: current.version + 1 };
      runs = runs.map((run) => (run.id === current.id ? next : run));
      return HttpResponse.json(next);
    }),
    http.get("/api/v1/autopilot/runs/:id/review", ({ params }) => {
      const run = runs.find((item) => item.id === params.id);
      if (!run)
        return HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
      return HttpResponse.json(reviewOf(run));
    }),
    http.post("/api/v1/autopilot/runs/:id/undo-skip", ({ request, params }) => {
      const current = runs.find((run) => run.id === params.id);
      const was = current && before.get(current.id);
      if (!current || !was)
        return HttpResponse.json({ error: { code: "run_closed", message: "" } }, { status: 409 });
      if (request.headers.get("If-Match") !== `"${current.version}"`)
        return HttpResponse.json({ error: { code: "conflict", message: "" } }, { status: 409 });
      note(request, null);
      before.delete(current.id);
      const next = { ...current, ...was, undoable: false, version: current.version + 1 };
      runs = runs.map((run) => (run.id === current.id ? next : run));
      return HttpResponse.json(next);
    }),
  ];
  return { handlers, sent };
}
