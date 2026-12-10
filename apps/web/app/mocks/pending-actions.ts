import type { PendingActionOut } from "@careeros/api-client";

// A fictional change an assistant asked for, for the mock API and the tests.
export function makePendingAction(overrides: Partial<PendingActionOut> = {}): PendingActionOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000a1",
    kind: "save_job",
    summary: "Save Data Engineer at Example Bank to your list",
    proposed_by: "assistant:tok-1",
    reason: "You said you like data jobs in Austin.",
    status: "pending",
    created_at: "2026-12-10T09:00:00Z",
    expires_at: "2026-12-11T09:00:00Z",
    decided_at: null,
    ...overrides,
  };
}
