import type {
  ChangeUpdateIn,
  DocumentOut,
  KeywordCheckOut,
  ParserViewOut,
  TaskOut,
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";

import { makeResume } from "./profile";

const RESUME_ID = makeResume().id;
const NOW = "2026-12-09T10:00:00Z";

// A fictional tailored draft of Ravi's resume: two rewritten lines and one added line, each with its proof.
export function makeDocument(overrides: Partial<DocumentOut> = {}): DocumentOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000a1",
    kind: "resume",
    job_id: "0193b0a0-0000-7000-8000-000000000101",
    resume_id: RESUME_ID,
    status: "draft",
    version: 1,
    fact_check: "passed",
    refused_changes: 2,
    lines: [
      { n: 1, text: "Ravi Kumar, Data Engineer", proof: [] },
      { n: 2, text: "Built daily data pipelines in Python and Spark at Example Bank.", proof: [] },
      { n: 3, text: "Moved 40 reports to Airflow, cutting run time from 6 hours to 2.", proof: [] },
    ],
    changes: [
      {
        id: "0193b0a0-0000-7000-8000-0000000000c1",
        line_n: 2,
        before: "Built daily data pipelines in Python and Spark at Example Bank.",
        after: "Built daily Spark data pipelines in Python at Example Bank.",
        reason: "Puts Spark first, as the job asks for Spark.",
        proof: [
          {
            resume_id: RESUME_ID,
            line_n: 2,
            text: "Built daily data pipelines in Python and Spark at Example Bank.",
          },
        ],
        status: "proposed",
      },
      {
        id: "0193b0a0-0000-7000-8000-0000000000c2",
        line_n: 1,
        before: null,
        after: "Works with Python, Spark and Airflow.",
        reason: "Names the three tools the job lists, all from your own lines.",
        proof: [
          {
            resume_id: RESUME_ID,
            line_n: 2,
            text: "Built daily data pipelines in Python and Spark at Example Bank.",
          },
          {
            resume_id: RESUME_ID,
            line_n: 3,
            text: "Moved 40 reports to Airflow, cutting run time from 6 hours to 2.",
          },
        ],
        status: "proposed",
      },
    ],
    frozen: false,
    sent_to: null,
    sent_at: null,
    created_at: NOW,
    ...overrides,
  };
}

// What a parser reads back from the draft's Word file: every field found, one column.
export const PARSER_VIEW: ParserViewOut = {
  readable: true,
  parse_score: 96,
  label: "Good",
  lines: makeDocument().lines.map((line) => line.text),
  fields: {
    name: "Ravi Kumar",
    email: "ravi@example.com",
    phone: null,
    links: [],
    sections: ["Experience", "Skills"],
    dates: 2,
  },
  columns: 1,
  unreadable_lines: 0,
  size_bytes: 14_200,
  over_size_limit: false,
};

// The job's skills against the draft: two shown, one with proof to tailor in, one with none.
export const KEYWORD_CHECK: KeywordCheckOut = {
  label: "Fair · 2 of 3 must-haves shown",
  coverage_score: 50,
  must: { shown: 2, total: 3 },
  listed: { shown: 0, total: 1 },
  nice: { shown: 0, total: 0 },
  items: [
    {
      name: "Python",
      need: "must",
      quote: "Python is required.",
      status: "shown",
      proof: "proven",
      stories: 2,
    },
    {
      name: "Spark",
      need: "must",
      quote: "Spark is required.",
      status: "shown",
      proof: "none",
      stories: 0,
    },
    {
      name: "Kafka",
      need: "must",
      quote: "Kafka is required.",
      status: "missing",
      proof: "none",
      stories: 0,
    },
    {
      name: "Snowflake",
      need: "listed",
      quote: "Snowflake is a plus.",
      status: "missing_with_evidence",
      proof: "mentioned",
      stories: 1,
    },
  ],
  fixes: [
    "Kafka: not in your resume or your stories. Add it only if it is true: tap I have this.",
    "Snowflake: you have proof (1 story). Tailor again to show it.",
  ],
  note:
    "A keyword check of your own file, read by rules, not AI. An employer's system may read it" +
    " differently; it is never a promise that a resume gets through.",
};

const STEPS = ["Reading the job", "Checking every change against your resume"];

const error = (status: number, code: string) =>
  HttpResponse.json({ error: { code, message: "" } }, { status });

/**
 * Tailoring endpoints that keep their state in memory and behave like the API: one task per
 * Idempotency-Key, a few polls of progress, then a draft; a change or an approval needs the version that
 * was loaded (else 409).
 */
export function tailorApi() {
  const keys = new Map<string, string>();
  const polls = new Map<string, number>();
  const documents = new Map<string, DocumentOut>();
  const task = (id: string, poll: number): TaskOut => {
    const done = poll >= STEPS.length;
    return {
      id,
      kind: "tailor",
      state: done ? "succeeded" : "running",
      progress: done ? 100 : 30 * (poll + 1),
      step: done ? null : (STEPS[poll] ?? null),
      result: done ? `/api/v1/documents/${makeDocument().id}` : null,
      error: null,
      created_at: NOW,
      updated_at: NOW,
    };
  };
  const handlers = [
    http.post("/api/v1/jobs/:jobId/tailor", ({ request, params }) => {
      const key = request.headers.get("Idempotency-Key");
      if (!key) return error(400, "idempotency_key_required");
      const id = keys.get(key) ?? crypto.randomUUID();
      keys.set(key, id);
      polls.set(id, polls.get(id) ?? 0);
      documents.set(makeDocument().id, makeDocument({ job_id: String(params.jobId) }));
      return HttpResponse.json({ task_id: id, state: "queued" }, { status: 202 });
    }),
    http.get("/api/v1/tasks/:id", ({ params }) => {
      const id = String(params.id);
      const poll = polls.get(id);
      if (poll === undefined) return error(404, "not_found");
      polls.set(id, poll + 1);
      return HttpResponse.json(task(id, poll));
    }),
    http.get("/api/v1/documents/:id", ({ params }) => {
      const document = documents.get(String(params.id));
      return document ? HttpResponse.json(document) : error(404, "not_found");
    }),
    http.patch("/api/v1/documents/:id/changes/:changeId", async ({ request, params }) => {
      const document = documents.get(String(params.id));
      if (!document) return error(404, "not_found");
      const stale = request.headers.get("If-Match") !== `"${document.version}"`;
      if (stale || document.status !== "draft") return error(409, "conflict");
      const { status } = (await request.json()) as ChangeUpdateIn;
      const next = {
        ...document,
        version: document.version + 1,
        changes: document.changes.map((c) => (c.id === params.changeId ? { ...c, status } : c)),
      };
      documents.set(document.id, next);
      return HttpResponse.json(next);
    }),
    http.post("/api/v1/documents/:id/approve", ({ request, params }) => {
      const document = documents.get(String(params.id));
      if (!document) return error(404, "not_found");
      const tag = request.headers.get("If-Match");
      if (!tag) return error(422, "validation_failed");
      if (tag !== `"${document.version}"` || document.status === "sent")
        return error(409, "conflict");
      const next = { ...document, status: "approved" as const, version: document.version + 1 };
      documents.set(document.id, next);
      return HttpResponse.json(next);
    }),
    // Approved drafts are the versions; pins are not kept in this fake.
    http.get("/api/v1/resume-versions", () =>
      HttpResponse.json({
        items: [...documents.values()]
          .filter((d) => d.status !== "draft")
          .map((d) => ({
            document_id: d.id,
            job_id: d.job_id,
            job_title: "Data Engineer",
            company: "Example Health",
            end_client: "Example Bank",
            status: d.status,
            approved_at: NOW,
            pinned_for: [],
          })),
        next_cursor: null,
      }),
    ),
    http.get("/api/v1/jobs/:jobId/resume-pins", () => HttpResponse.json([])),
    http.get("/api/v1/documents/:id/parser-view", ({ params }) =>
      documents.has(String(params.id)) ? HttpResponse.json(PARSER_VIEW) : error(404, "not_found"),
    ),
    http.post("/api/v1/documents/:id/keyword-check", ({ params }) =>
      documents.has(String(params.id)) ? HttpResponse.json(KEYWORD_CHECK) : error(404, "not_found"),
    ),
  ];
  return { handlers, documents };
}
