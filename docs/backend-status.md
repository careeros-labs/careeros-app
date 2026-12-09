# Backend status

Read this first. Updated at the end of every slice. Last update: 2026-12-09 (night).

## Branches (local only; stacked; each one becomes one PR, in this order)

| Branch | What it adds | Review |
|---|---|---|
| `feature/db-layer` | Roles (`infra/db/roles.sql`), connection pools, `scoped_tx` (user + workspace per transaction, membership check), migration 0001 (workspaces, users, memberships), FORCE RLS everywhere | OK |
| `feature/identity` | Magic-link sign-in, sessions in a `__Host-` cookie, signed CSRF, `/me`, SMTP mailer (fails closed outside dev), route walker test, migration 0002 | OK |
| `feature/task-queue` | Task queue with leases, fencing tokens, back-off, dead tasks, leader lease, `task_lease_is_current`, migration 0003 | OK |
| `feature/job-ingest` | `safe_fetch` (public addresses only, pinned IP, size/time caps); Greenhouse/Lever/Ashby readers, facts with proof, upsert + expiry, board failures + pause, scheduler, `worker_main` CLI, migration 0004 | fetch OK; collect in re-review |
| `feature/jobs-api` | `GET /api/v1/jobs/search`, `GET /api/v1/jobs/{id}` (facts with quotes, unknown = null) | OK |
| `feature/tracker` | Applications (one per job per workspace, 12 stages, timeline, If-Match versions), `my_application` on job cards, shared cursor, migration 0005 | in review |

Branch SHAs move when a lower branch is fixed; `git branch -v` shows them. Rebase the stack with
`git rebase --update-refs origin/main` from the top branch; fix a lower commit with
`git commit --fixup=<sha>` then `GIT_SEQUENCE_EDITOR=true git rebase -i --autosquash --update-refs feature/db-layer`.

## How to run

```
make setup && make db          # Homebrew Postgres 18 on :5433; creates roles + the dev database, migrates
make api                       # API on :8000 (CAREEROS_ENV=dev; sign-in links land in apps/api/.outbox/)
cd apps/api && uv run python -m careeros_api.worker_main add-board https://jobs.lever.co/<slug> --company "Name"
cd apps/api && uv run python -m careeros_api.worker_main scheduler   # queues due boards
cd apps/api && uv run python -m careeros_api.worker_main worker      # reads them
git add -A && make check       # the gate; stage first (the contract check diffs the index)
```

Set `CAREEROS_ALLOWED_EMAILS` (founders only) in `.env`. Outside dev the API needs `CAREEROS_SECRET_KEY` and SMTP settings.

## Open blockers

- Pushing and opening PRs is blocked by the permission system until the owner allows it; nothing is on GitHub yet.
- `short_id` on applications needs a per-workspace counter (book: "Achyuth to confirm").
- Google sign-in waits for the owner's Google OAuth client.

## Known shortcuts (tracked)

- No per-IP rate limit on sign-in yet (`rate_counters` table comes before outside users).
- Search uses ILIKE and an exact count; switch to the `job_search` table before ~100k jobs.
- No per-host token bucket (`host_buckets`); one board per task is enough for the founders.
- Applications are keyed on `job_id` until `requisitions` exist.

## Next (book order)

1. Profile: resume upload + text, profile facts (titles, skills, places, rates, work status) — CO-PROF, CO-PARSE.
2. Fit: rule-based match score with reasons on job cards (`fit`) — CO-FIT.
3. Saved searches and alerts — CO-SRCH-06, CO-NTF.
4. Google sign-in; founders' Gmail (forwarding first) — CO-MAIL-17.
