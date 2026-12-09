# API changelog

Add one dated line in every PR that changes `packages/schema/openapi.json` (CI checks this).
A breaking change (a removed or renamed field or endpoint, a field made required, a changed type, narrower input)
needs either a new `/api/v2/...` path or an entry like `- 2026-12-09 BREAKING: removed GET /api/v1/x`,
signed off by both founders in the PR.

- 2026-12-09 Contract started with `GET /api/v1/health`.
- 2026-12-09 Added sign-in: `POST /auth/email/start` (startEmailSignIn, always 202), `POST /auth/email/verify` (verifyEmailSignIn, returns MeOut, 400 magic_link_used_or_expired), `POST /auth/logout` (signOut, needs X-CSRF-Token), `GET /api/v1/me` (getMe: id, email, name, role, workspace_id, flags). Errors use ErrorOut.
- 2026-12-09 Added jobs: `GET /api/v1/jobs/search` (searchJobs: q, location, workplace[], employment_type[], tax_terms[], posted_within in days 1/3/7/14, limit 1-100, cursor; returns JobSearchOut {items: JobCard[], next_cursor, approx_total}, newest first) and `GET /api/v1/jobs/{job_id}` (getJob: JobDetail, 404 not_found). Unknown facts are null. MeOut.flags now has `jobs: true`.
