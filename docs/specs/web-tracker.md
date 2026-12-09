# Spec: Applications tracker — save and stages        Lead: Phanindra   Flag: `tracker` (GET /me flags; missing = off)   Order: 3 of 3
Requirements: CO-TRK-01 (stages incl. Submitted by vendor, Negotiating), CO-APP-09 / H4 (one row per opening),
CO-UX-08 (drag has buttons), NFR-10 (WCAG 2.2 AA: 1.3.1 tables, 2.5.7 dragging, 4.1.3 status), H7

## User story
As a job seeker, every job I save shows up in Applications. I see them as a list (or a board), move one to the next
stage in one click, and can undo a wrong move within 10 seconds.

## API (PROPOSED — contract PR first, then `make gen`; style of API §2, §6, §7, §9.2)
POST  /api/v1/applications        operation_id createApplication   body {job_id}
      -> 201 Application (stage saved) · 200 the existing Application when this opening (requisition) is already
         tracked (Save twice = no error, no second row) · 404 not_found (job not visible to me)
GET   /api/v1/applications        operation_id listApplications
      ?stage=saved&stage=applied (repeatable) &limit=25 &cursor=<opaque>
      -> 200 {items: Application[], next_cursor}   order: last stage change first
PATCH /api/v1/applications/{id}   operation_id updateApplication   header If-Match: "<version>"   body {stage}
      -> 200 Application (version + 1; the server writes the stage-change event with actor=user)
      -> 409 conflict (version changed elsewhere) · 404 not_found · 422 validation_failed
Application = {id, short_id, stage, stage_changed_at, created_at, version,
               job: {id, title, company_name, workplace}}
stage = application_stage enum (API §9.2): saved, applied, submitted_by_vendor, screening, assessment, interview,
        offer, negotiating, accepted, rejected, withdrawn, ghosted. The client takes it from the generated type.

## Screens and states
S17 `/applications` — tabs Active / Closed and view List / Board, both in the URL (`?tab=active&view=list`).
- Active = saved … negotiating; Closed = accepted, rejected, withdrawn, ghosted. The grouping map is typed
  `satisfies Record<ApplicationStage, "active" | "closed">`, so a new stage in the contract fails the type check.
- List (default): a real `<table>` — Job, Company, Stage, Changed ("3 days ago"). Stage cell is a labelled
  `<select>` ("Stage for Python Data Engineer"). Job title links to the job (`/jobs/:jobId`).
- Board: one column per active stage (8), cards with title + company + the same Stage `<select>`. No drag in this
  slice, so nothing is drag-only. On a phone the board shows one column at a time with a stage picker.
  The board asks once with `limit=100` and groups on the client (shortcut: over 100 active rows the board shows
  "Showing 100 — use the list"; change when someone tracks that many).
- Stage change (optimistic, client §5): the row moves at once; toast "Moved to Interview · Undo" (role=status,
  10 s, Undo is a real button). Undo = PATCH back to the old stage with the new version. Error: the row goes
  back and says "Could not change the stage. Try again."; 409 conflict: "This changed somewhere else." + reload.
- Words: "Submitted by vendor", "Negotiating", …; rejected / withdrawn / ghosted are grey "Closed" pills, never red.
  Status is word + pill, never colour only. Unknown stage value: grey "Unknown" pill, row still shown.
- empty Active: "No applications yet. Save a job in Jobs and it shows up here." + [Find jobs] · empty Closed:
  "Nothing closed yet." · loading: skeleton rows after 300 ms · error: plain words + Try again
- More rows: "Show more" button (next_cursor), never endless scroll.

## Acceptance checks (test names; Vitest + MSW, one Playwright flow)
applications.test.tsx: shows saved applications in a table by default
applications.test.tsx: puts tab and view in the URL and keeps them after reload
applications.test.tsx: stage change moves the row at once and shows "Moved to … · Undo"
applications.test.tsx: Undo sends the old stage with the new version
applications.test.tsx: a failed stage change puts the row back and says so
applications.test.tsx: shows submitted_by_vendor and negotiating with plain words, and an unknown stage as "Unknown"
applications.test.tsx: board view has a Stage select on every card (no drag-only action)
e2e/tracker.spec.ts: Ravi saves a job in Jobs, sees it in Applications, moves it to Applied, undoes (axe clean)

## Files the builder may touch
apps/web/app/routes.ts (add /applications under the signed-in layout) · apps/web/app/routes/applications.tsx ·
apps/web/app/features/applications/** (new) · apps/web/e2e/tracker.spec.ts · packages/api-client/src/generated only
through `make gen`. The Save button itself is in features/jobs (web-jobs.md); this slice does not touch it.

## Not in this slice
Application page S18 (notes, next step, reminders, timeline) · drag and drop · "Updates to check" review queue from
email · Ghosted auto-close · "Last sign of life", "Probably closed" · LinkedIn import · Interviews / Offers / RTRs /
Contracts tabs · batch actions and Approve all · unsave / delete an application · Compact density switch, J/K keys.

## Numbers we will watch
Saves → applied rate; stage changes undone within 10 s (a high number means the select is easy to mis-click).

## Contract changes needed (for the backend chat)
1. `POST /applications {job_id}`: 201 new, **200 existing** for the same opening (one row per workspace + requisition).
2. `GET /applications` with repeatable `stage` filter, cursor list, ordered by `stage_changed_at` desc.
3. `PATCH /applications/{id} {stage}` with `If-Match` version → `409 conflict`; the server writes the stage event.
4. `application_stage` enum exactly as API §9.2 (incl. `submitted_by_vendor`, `negotiating`) as one named schema.
5. Application fields: `id, short_id, stage, stage_changed_at, created_at, version, job{id, title, company_name, workplace}`.
6. Cross-user tests: Meera gets 404 on Ravi's application for GET, PATCH and on POST with Ravi's private job.
7. `flags.tracker` in GET /me (see web-sign-in.md item 5).
