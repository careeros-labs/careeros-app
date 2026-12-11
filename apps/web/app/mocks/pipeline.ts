import type { ApplicationOut, MailMessageOut, TodayOut } from "@careeros/api-client";

import { makeApplication } from "./applications";
import { makeInterview, makeToday, makeTodayApplication } from "./today";

// A fictional job hunt for the demo and e2e: 11 applications across the five columns, vendor mail
// and one interview. Dates follow "now", so the stale marks always look the same.
const DAY = 86_400_000;
const ago = (days: number) => new Date(Date.now() - days * DAY).toISOString();
const id = (n: number) => `0193b0a0-0000-7000-8000-00000000c${String(n).padStart(3, "0")}`;

type Row = [string, string, string, ApplicationOut["stage"], number, number | null];
const ROWS: Row[] = [
  ["Sr Data Engineer (Java)", "Brightwell Health", "Nexora", "saved", 2, null],
  ["Python ETL Lead", "Corvane Bank", "StaffLoop", "saved", 4, null],
  ["Data Platform Engineer", "Tallis Energy", "Nexora", "saved", 5, null],
  ["Spark / Kafka Engineer", "Orrin Logistics", "Pinecrest", "applied", 3, 3],
  ["Data Engineer (W2)", "Halden Media", "TalentBay", "applied", 7, 7],
  ["Java Backend + Data", "Meridian Pay", "StaffLoop", "applied", 1, 1],
  ["Airflow Engineer", "Quill Retail", "Pinecrest", "applied", 9, 9],
  ["Sr Data Engineer", "Fenwick Insurance", "Nexora", "screening", 2, 6],
  ["Snowflake Developer", "Auric Labs", "TalentBay", "screening", 4, 9],
  ["Data Eng Contractor", "Brightwell Health", "Nexora", "interview", 1, 12],
  ["Python Data Engineer", "Larkspur Cloud", "Pinecrest", "offer", 1, 14],
];

export const PIPELINE_APPS: ApplicationOut[] = ROWS.map(
  ([title, company, , stage, inStage, applied], n) =>
    makeApplication({
      id: id(n),
      stage,
      stage_changed_at: ago(inStage),
      applied_at: applied === null ? null : ago(applied),
      job: {
        id: id(100 + n),
        title,
        company_name: `${company} via ${ROWS[n]![2]}`,
        workplace: "remote",
      },
    }),
);

// Not makeMail: that file loads the test server, which must stay out of the browser bundle.
const makeMail = (o: Partial<MailMessageOut>): MailMessageOut => ({
  id: "m0",
  received_at: ago(1),
  direction: "received",
  last_contact_at: ago(1),
  from_address: "",
  subject: "",
  category: "unknown",
  reason: null,
  kind: null,
  sender_warnings: [],
  document_mention: null,
  application: null,
  suggestions: [],
  moved: null,
  screener: { vendor_key: null, ask: false, answer: null, muted_until: null },
  ...o,
});

export const PIPELINE_MAIL: MailMessageOut[] = [
  makeMail({
    id: "m1",
    category: "recruiter_outreach",
    subject: "Call confirmed? Fenwick Insurance",
    from_address: "recruiter@nexora.example.com",
    application: null,
  }),
  makeMail({
    id: "m2",
    category: "info_request",
    subject: "Rate sheet request: Auric Labs",
    from_address: "desk@talentbay.example.com",
    application: null,
  }),
  makeMail({
    id: "m3",
    category: "rejection",
    subject: "Update on your application",
    from_address: "no-reply@hire.example.com",
  }),
];

export function pipelineToday(): TodayOut {
  const [saved, applied, stale] = [PIPELINE_APPS[2]!, PIPELINE_APPS[4]!, PIPELINE_APPS[6]!];
  const waiting = (a: ApplicationOut, next: string) =>
    makeTodayApplication({
      id: a.id,
      job_id: a.job.id,
      job_title: a.job.title,
      company_name: a.job.company_name,
      stage: a.stage,
      days_waiting: 7,
      next_step: next,
    });
  return makeToday({
    saved_not_applied: [waiting(saved, "Review and apply. It has waited 5 days in Saved.")],
    follow_ups_due: [
      waiting(applied, "Follow up. 7 days passed and vendors usually answer in 2."),
      waiting(stale, "Posting looks gone. Drop it or send a nudge."),
    ],
    interviews_soon: [
      makeInterview({
        application_id: PIPELINE_APPS[9]!.id,
        job: PIPELINE_APPS[9]!.job,
        starts_at: new Date(Date.now() + 3 * DAY).toISOString(),
        ends_at: new Date(Date.now() + 3 * DAY + 3_600_000).toISOString(),
      }),
    ],
  });
}
