import type { MailStatusOut, MeOut } from "@careeros/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { setupServer } from "msw/node";
import type { ComponentType } from "react";
import { createRoutesStub, useLocation } from "react-router";
import { afterAll, afterEach, beforeAll } from "vitest";

import { makePlan } from "./plan";

// Fake API for screen tests: Ravi is signed in; each test adds the handlers it needs. Fictional data only.
const ravi: MeOut = {
  id: "0193b0a0-0000-7000-8000-000000000001",
  email: "ravi@example.com",
  name: "Ravi",
  role: "member",
  workspace_id: "0193b0a0-0000-7000-8000-000000000002",
  flags: { jobs: true, tracker: true, profile: true },
  needs_acceptance: false,
  timezone: "America/New_York",
};
// No mailbox connected, and this person may not connect one, unless a test says otherwise.
export const NO_MAILBOX: MailStatusOut = {
  connected: false,
  can_connect: false,
  provider: null,
  address: null,
  scopes: [],
  connected_at: null,
  last_sync_at: null,
  last_checked_at: null,
  needs_reconnect: false,
  paused: false,
  drafts_enabled: false,
  keep_mail: "until_deleted",
  older_mail: null,
  last_run: null,
  skip_streak: 0,
  reading_broken: false,
  counts: { messages: 0, jobs: 0, by_category: [] },
  auto_replies: { allowed: false, send_granted: false, types: [], hold_minutes: 10 },
};
export const server = setupServer(
  http.get("/api/v1/me", () => HttpResponse.json(ravi)),
  // No profile yet, unless a test says otherwise.
  http.get("/api/v1/profiles", () => HttpResponse.json([])),
  http.get("/api/v1/profiles/:id/answers", () => HttpResponse.json({ items: [] })),
  // No interviews, follow-ups or job boards, unless a test says otherwise.
  http.get("/api/v1/interviews", () => HttpResponse.json({ items: [] })),
  http.get("/api/v1/follow-ups", () => HttpResponse.json({ items: [] })),
  http.get("/api/v1/follow-ups/settings", () =>
    HttpResponse.json({ follow_up_days: 7, ghost_days: 21 }),
  ),
  http.get("/api/v1/sources/health", () => HttpResponse.json([])),
  http.get("/api/v1/plan", () => HttpResponse.json(makePlan())),
  http.get("/api/v1/admin/sources/suggestions", () => HttpResponse.json([])),
  // No saved Applications views, unless a test says otherwise.
  http.get("/api/v1/applications/views", () => HttpResponse.json([])),
  // Nothing watched, unless a test says otherwise.
  http.get("/api/v1/watches", () => HttpResponse.json({ items: [] })),
  // No account deletion waiting.
  http.get("/api/v1/me/deletion", () => HttpResponse.json(null)),
  http.get("/api/v1/mail/status", () => HttpResponse.json(NO_MAILBOX)),
  // No referral asks, unless a test says otherwise.
  http.get("/api/v1/referrals", () => HttpResponse.json({ items: [] })),
);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  cleanup();
  server.resetHandlers();
});
afterAll(() => server.close());

function Address() {
  const { pathname, search } = useLocation();
  return <output aria-label="Address">{pathname + search}</output>;
}

/** Renders the screens at `path`, each with an output called "Address" that shows the current URL. */
export function renderScreens(screens: Record<string, ComponentType>, path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const Stub = createRoutesStub(
    Object.entries(screens).map(([route, Screen]) => ({
      path: route,
      Component: () => (
        <>
          <Screen />
          <Address />
        </>
      ),
    })),
  );
  return render(
    <QueryClientProvider client={client}>
      <Stub initialEntries={[path]} />
    </QueryClientProvider>,
  );
}
