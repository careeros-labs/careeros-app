# API changelog

Add one dated line in every PR that changes `packages/schema/openapi.json` (CI checks this).
A breaking change (a removed or renamed field or endpoint, a field made required, a changed type, narrower input)
needs either a new `/api/v2/...` path or an entry like `- 2026-12-09 BREAKING: removed GET /api/v1/x`,
signed off by both founders in the PR.

- 2026-12-09 Contract started with `GET /api/v1/health`.
- 2026-12-09 Added sign-in: `POST /auth/email/start` (startEmailSignIn, always 202), `POST /auth/email/verify` (verifyEmailSignIn, returns MeOut, 400 magic_link_used_or_expired), `POST /auth/logout` (signOut, needs X-CSRF-Token), `GET /api/v1/me` (getMe: id, email, name, role, workspace_id, flags). Errors use ErrorOut.
- 2026-12-09 Added jobs: `GET /api/v1/jobs/search` (searchJobs: q, location, workplace[], employment_type[], tax_terms[], posted_within in days 1/3/7/14, limit 1-100, cursor; returns JobSearchOut {items: JobCard[], next_cursor, approx_total}, newest first) and `GET /api/v1/jobs/{job_id}` (getJob: JobDetail, 404 not_found). Unknown facts are null. MeOut.flags now has `jobs: true`.
- 2026-12-09 Added the tracker: `POST /api/v1/applications` (createApplication {job_id}: 201 new, 200 if already saved; needs X-CSRF-Token), `GET /api/v1/applications` (listApplications: stage[], limit, cursor; newest stage change first), `GET /api/v1/applications/{application_id}` (getApplication), `PATCH /api/v1/applications/{application_id}` (updateApplication {stage}, header If-Match = version; old version gives 409 conflict). ApplicationStage has 12 values incl. submitted_by_vendor and negotiating. JobCard/JobDetail gain my_application {id, stage} | null. MeOut.flags adds tracker: true.
- 2026-12-09 Added profiles: `GET/POST /api/v1/profiles` (listProfiles, createProfile {name}; the first is the default), `GET/PUT /api/v1/profiles/{profile_id}/preferences` (getPreferences, putPreferences: titles[], places[], workplace onsite_or_remote|onsite_preferred|remote_preferred|remote_only, employment_types[], tax_terms[], rate_floor {amount decimal, currency ISO, period}, skills[]), `POST /api/v1/resumes` (uploadResume, multipart file: PDF or DOCX up to 10 MB; 201 new, 200 same file again; 413/415), `GET /api/v1/resumes` (listResumes), `GET /api/v1/resumes/{resume_id}/lines` (getResumeLines: numbered lines). MeOut.flags adds profile: true.
