import type { SourceHealth, SystemHealth } from "@careeros/api-client";

// Fictional job boards for the mock API and the tests.
export const SOURCES: SourceHealth[] = [
  {
    id: "0193b0a0-0000-7000-8000-00000000d001",
    company: "Acme Analytics",
    reader: "greenhouse",
    url: "https://boards.example.com/acme",
    tier: "hot",
    status: "ok",
    last_read_at: "2026-12-09T08:00:00Z",
    last_checked_at: "2026-12-09T08:00:00Z",
    next_read_at: "2026-12-09T09:00:00Z",
    jobs: 42,
    jobs_today: 3,
    last_error: null,
    fail_count: 0,
  },
  {
    id: "0193b0a0-0000-7000-8000-00000000d002",
    company: "Example Bank",
    reader: "workday",
    url: "https://jobs.example.com/bank",
    tier: "normal",
    status: "failing",
    last_read_at: "2026-12-08T08:00:00Z",
    last_checked_at: "2026-12-09T07:30:00Z",
    next_read_at: "2026-12-09T10:00:00Z",
    jobs: 7,
    jobs_today: 0,
    last_error: "The board did not answer in time.",
    fail_count: 2,
  },
  {
    id: "0193b0a0-0000-7000-8000-00000000d003",
    company: "Lakeside Talent Partners",
    reader: "lever",
    url: "https://jobs.example.com/lakeside",
    tier: "cold",
    status: "paused",
    last_read_at: null,
    last_checked_at: "2026-12-07T07:30:00Z",
    next_read_at: null,
    jobs: 0,
    jobs_today: 0,
    last_error: "The board's address no longer exists.",
    fail_count: 6,
  },
];

// The background work as the team sees it: the worker is alive, the scheduler stopped.
export const SYSTEM_HEALTH: SystemHealth = {
  worker_seen_at: new Date().toISOString(),
  scheduler_seen_at: "2026-12-09T06:00:00Z",
  tasks_waiting: 4,
  tasks_failed: 1,
  oldest_waiting_at: "2026-12-09T07:55:00Z",
};
