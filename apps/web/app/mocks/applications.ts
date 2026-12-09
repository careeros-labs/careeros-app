import type { ApplicationListOut, ApplicationOut } from "@careeros/api-client";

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
