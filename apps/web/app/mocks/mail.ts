import type { MailMessageOut, MailStatusOut } from "@careeros/api-client";

import { makeApplication } from "./applications";
import { NO_MAILBOX } from "./test-server";

// Fictional job mail for the inbox tests.
export function makeMail(overrides: Partial<MailMessageOut> = {}): MailMessageOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000m1",
    received_at: "2026-12-08T15:00:00Z",
    direction: "received",
    from_address: "no-reply@hire.lever.co",
    last_contact_at: "2026-12-08T15:00:00Z",
    subject: "Update on your application",
    category: "rejection",
    reason: "Says the application will not move forward.",
    kind: null,
    sender_warnings: [],
    document_mention: null,
    application: makeApplication({ stage: "applied", version: 4 }),
    suggestions: [],
    moved: null,
    screener: { vendor_key: null, ask: false, answer: null, muted_until: null },
    ...overrides,
  };
}

export const CONNECTED: MailStatusOut = {
  ...NO_MAILBOX,
  connected: true,
  can_connect: true,
  provider: "google",
  address: "ravi@example.com",
  scopes: ["https://www.googleapis.com/auth/gmail.readonly"],
  connected_at: "2026-12-01T09:00:00Z",
  last_sync_at: "2026-12-08T15:05:00Z",
  last_checked_at: "2026-12-08T15:05:00Z",
  counts: {
    messages: 2,
    jobs: 0,
    by_category: [
      { category: "offer", messages: 1 },
      { category: "rejection", messages: 1 },
    ],
  },
};
