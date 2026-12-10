import type {
  ApplicationImportIn,
  ApplicationImportMapping,
  ApplicationImportPreviewOut,
  ApplicationListOut,
  ApplicationOut,
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";

// Any uploaded spreadsheet reads as these fictional rows; a chosen column shows in the mapping.
const GUESSED: ApplicationImportMapping = {
  company: "Company",
  title: "Role",
  link: "Link",
  stage: "Status",
  applied_on: "Date applied",
  notes: null,
};
export const importHandlers = [
  http.post("/api/v1/applications/import/preview", async ({ request }) => {
    const form = await request.formData();
    const mapping = { ...GUESSED };
    for (const field of Object.keys(GUESSED) as (keyof ApplicationImportMapping)[]) {
      const chosen = form.get(field);
      if (typeof chosen === "string") mapping[field] = chosen === "-" ? null : chosen;
    }
    const preview: ApplicationImportPreviewOut = {
      format: "spreadsheet",
      month_first_dates: true,
      headers: ["Company", "Role", "Link", "Status", "Date applied", "Recruiter"],
      mapping,
      rows: [
        {
          line: 2,
          action: "create",
          reason: null,
          company: "Example Bank",
          title: "Data Engineer",
          link: "https://jobs.example.com/bank/1",
          stage: "interview",
          applied_on: "2026-11-02",
          notes: null,
        },
        {
          line: 3,
          action: "create",
          reason: null,
          company: "Example Health",
          title: "Java Developer",
          link: null,
          stage: "applied",
          applied_on: "2026-11-20",
          notes: null,
        },
        {
          line: 4,
          action: "skip",
          reason: "no_company_or_title",
          company: "",
          title: "Analyst",
          link: null,
          stage: "applied",
          applied_on: null,
          notes: null,
        },
      ],
    };
    return HttpResponse.json(preview);
  }),
  http.post("/api/v1/applications/import", async ({ request }) => {
    const { rows } = (await request.json()) as ApplicationImportIn;
    return HttpResponse.json({ created: rows.length, skipped: 0 });
  }),
];

// Fictional applications for the mock API and the tests.
export function makeApplication(overrides: Partial<ApplicationOut> = {}): ApplicationOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000f1",
    stage: "saved",
    stage_changed_at: "2026-12-07T09:00:00Z",
    applied_at: null,
    created_at: "2026-12-07T09:00:00Z",
    version: 3,
    tags: [],
    archived_at: null,
    job: {
      id: "0193b0a0-0000-7000-8000-00000000a001",
      title: "Senior Data Engineer",
      company_name: "Acme Analytics",
      workplace: "remote",
    },
    ...overrides,
  };
}

export function applicationPage(
  items: ApplicationOut[],
  nextCursor: string | null = null,
): ApplicationListOut {
  return { items, next_cursor: nextCursor };
}
