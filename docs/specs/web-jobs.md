# Spec: Jobs — search and job detail        Lead: Phanindra   Flag: `jobs` (from GET /me flags; missing = off)   Order: 2 of 3
Requirements: CO-SRCH-01, CO-SRCH-02, CO-SRCH-10, CO-TAX-01, CO-ING-06 (ghost filter), CO-LEGAL-03, H6, NFR-03, NFR-10

## User story
As a contract job seeker, I search jobs with a few chips (C2C, Remote, posted in 3 days), open one, see its
facts with the sentence from the posting each fact came from, and click Save to track it.

## API (PROPOSED — contract PR first, then `make gen`; style of API §2, §6, §7)
GET /api/v1/jobs/search  operation_id searchJobs
    ?q=python &location=Austin%2C%20TX &workplace=remote&workplace=hybrid (repeatable)
    &employment_type=contract (repeatable) &tax_terms=c2c (repeatable) &posted_within=1|3|7|14 (days)
    &sponsors_visa=true &hide_ghost=true &limit=25 &cursor=<opaque>
    -> 200 {items: JobCard[], next_cursor: string|null, approx_total: int}   sort: newest first
    JobCard = {id, title, company:{id,name,kind}, workplace, locations[], employment_type[], tax_terms[],
               pay:{min,max: Money|null, pay_type}|null, posted_at, first_seen_at, my_application:{id,stage}|null}
GET /api/v1/jobs/{id}    operation_id getJob   -> 200 JobDetail | 404 not_found
    JobDetail = JobCard fields + facts, each a Fact {value, quote, source, confidence} (unknown = value null):
      employment_type, tax_terms, workplace, locations, pay, work_authorization, end_client
    + description (plain text), apply_url, source:{name, url}, quality_flags[{code, reason}]
Errors: 422 validation_failed (bad filter value), 429 rate_limited, 503 upstream_unavailable, 401.
Save uses POST /api/v1/applications from web-tracker.md (same contract PR).

## Screens and states
S09 `/jobs` (split view: list left, detail right; on a phone the detail is its own page `/jobs/:jobId`)
- Every filter lives in the URL, for example `/jobs?q=python&tax_terms=c2c&workplace=remote&posted_within=3`;
  the open job is `/jobs/:jobId?<same query>`. Back and reload keep everything. Search runs on Enter / Search button.
- 8 chips in one horizontal row: Contract · C2C · W2 · Remote · Hybrid · Sponsors visa · Posted in… (menu 1 / 3 / 7 / 14
  days) · Hide ghost jobs. "More" opens the rest: Full-time, 1099, Contract-to-hire, Part-time, Internship,
  Temporary, Onsite, and a Location text field. Chips are toggle buttons (aria-pressed) in a labelled group;
  "Clear filters" shows only when a filter is on. Chip values come from the generated enums, never typed by hand.
- "About 41 jobs" from approx_total. "Show more jobs" button loads the next cursor page (useInfiniteQuery).
- Card: title, company, workplace, pay ("$60–68/hr C2C" via Intl) or "Pay not stated", "Posted 3 days ago",
  a "Saved" pill when my_application is set. Outside text sits in `<bdi>`.
- loading: old list stays; skeleton rows after 300 ms · error: plain words from error.code + Try again (filters kept)
- empty, no filters: "Search for a job title or skill." · empty with filters: "No jobs match. Try removing a
  filter." + one remove button per active chip + Clear filters · unknown enum value: grey "Unknown" pill.
S10 job detail (right pane, or `/jobs/:jobId`)
- Order: pay and tax type → work authorization → employment type, workplace, location, end client → description.
- Each fact: the value, then its quote in a quote chip ("“C2C or W2” — from the posting"); value null → "Not
  stated" (never guessed). Work authorization shows the quote + "Not legal advice; check it yourself."
- quality_flags as words ("Possible ghost job: open 90 days, reposted 4×"), shown, never used to hide the job.
- Description is plain text only (`white-space: pre-line`), never HTML. Apply link via `SafeLink` ("Open on
  Example Bank's site").
- Save button (optimistic, per client §11.3): "Save" → "Saved · Open in Applications". On error it goes back to
  "Save" and says "Could not save. Try again." A second Save of the same opening shows the existing one.
- 404: "This job was removed." + link back to the list. Loading: skeleton of the header after 300 ms.

## Acceptance checks (test names; Vitest + MSW, one Playwright flow)
jobs-search.test.tsx: puts each chip and the search text into the URL and reads them back after reload
jobs-search.test.tsx: chips are toggle buttons with aria-pressed inside a labelled group
jobs-search.test.tsx: shows "No jobs match" with one remove button per active filter
jobs-search.test.tsx: "Show more jobs" asks for the next_cursor page and stops when it is null
job-detail.test.tsx: shows each fact with its quote, and "Not stated" when the value is null
job-detail.test.tsx: shows a description containing <script> as plain text
job-detail.test.tsx: Save turns into "Saved" at once and goes back on a server error
e2e/jobs.spec.ts: Ravi filters C2C + Remote + 3 days, opens a job, saves it (axe: no serious or critical issue)

## Files the builder may touch
apps/web/app/routes.ts (add /jobs and /jobs/:jobId under the signed-in layout) · apps/web/app/routes/jobs.tsx
· apps/web/app/features/jobs/** (new: components, filters.ts for URL <-> filters, tests) · apps/web/e2e/jobs.spec.ts
· packages/api-client/src/generated only through `make gen`. Needs `SafeLink`: if it does not exist yet, add it once
in apps/web/app/lib/safe-link.tsx with its own test.

## Not in this slice
Fit score and fit sort, "why this job", eligibility verdict · tailoring, cover letter, apply, Apply for me · Pass and
the Passed view · chip counts and facets, "N hidden", "C2C hides 212 jobs" hint · New since last visit, saved
searches, Notify me · employer-activity chips, vendors / Same opening, RTR guard, rate converter · natural-language
search · pay sort · J/K/S/P keys · More-chips beyond the list above (OPT/CPT, H-1B transfer, citizenship, new grad,
non-profit, hide staffing, industry, years, company size).

## Numbers we will watch
Search P95 (< 500 ms, NFR-03); share of searches with 0 results; Saves per search.

## Contract changes needed (for the backend chat)
1. `GET /jobs/search` with the params above (repeatable list params; `posted_within` as days 1/3/7/14 — the API §14.1
   example says `1d`; pick one), cursor list + `approx_total`, newest first.
2. `GET /jobs/{id}` with the Fact shape `{value, quote, source, confidence}` for the 7 facts above, plain-text
   description, `apply_url`, `source`, `quality_flags[{code, reason}]`.
3. `my_application: {id, stage} | null` on JobCard and JobDetail (so the Saved state shows without a second call).
4. `sponsors_visa` and `hide_ghost` need company/ghost data; if not ready, leave them out of the contract and the
   two chips are not drawn until they appear.
5. Server owns tax-term matching (for example `c2c` also matches `corp_to_corp_ok`); the client sends only the chip value.
6. `flags.jobs` in GET /me (see web-sign-in.md item 5).
