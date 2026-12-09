# Backend status

Read this first. Updated at the end of every slice. Last update: 2026-12-09 (after the more-boards slice).
Read this first. Updated at the end of every slice. Last update: 2026-12-09 (after the applications-export slice).

## Branches (local only; stacked; each one becomes one PR, in this order)

| Branch | What it adds | Review |
|---|---|---|
| `feature/db-layer` | Roles (`infra/db/roles.sql`), connection pools, `scoped_tx` (user + workspace per transaction, membership check), migration 0001 (workspaces, users, memberships), FORCE RLS everywhere | OK |
| `feature/identity` | Magic-link sign-in, sessions in a `__Host-` cookie, signed CSRF, `/me`, SMTP mailer (fails closed outside dev), route walker test, migration 0002 | OK |
| `feature/task-queue` | Task queue with leases, fencing tokens, back-off, dead tasks, leader lease, `task_lease_is_current`, migration 0003 | OK |
| `feature/job-ingest` | `safe_fetch` (public addresses only, pinned IP, size/time caps); Greenhouse/Lever/Ashby readers (untrusted data cleaned; facts never invented), upsert + expiry, board failures + pause, scheduler, `worker_main` CLI, migration 0004 | OK |
| `feature/jobs-api` | `GET /api/v1/jobs/search`, `GET /api/v1/jobs/{id}` (facts with quotes, unknown = null) | OK |
| `feature/tracker` | Applications (one per job per workspace, 12 stages, timeline, ETag / If-Match versions), `my_application` on job cards, shared cursor, migration 0005 | OK |
| `feature/profile` | Profiles (one default), preferences as versioned facts (`profile_facts`), resume upload (PDF/DOCX → numbered lines in a worker thread, same file stored once, type from magic bytes, lying zip sizes and size bombs refused, any parser failure = 415), migration 0006 | OK |
| `feature/fit` | Fit score 0–100 + label + reasons on job cards from the default profile's preferences (`matching/fit.py`, pure rules, `rules/weights.json`; skills < 20%; excluded employment type caps at 40; unknown = check, half points; pay compared only with the floor for the same tax term, within 10% = check) | OK (1 should-fix: short skills) |
| `feature/job-card-details` | `apply_url` and `workplace_quote` on job cards, the job's workplace on applications (frontend gaps) | not yet reviewed |
| `feature/poster-kind` | Who posted each job (employer / staffing agency / consulting / unknown) with proof, from Achyuth's old rules and tests | not yet reviewed |
| `feature/work-authorization` | Job detail `work_authorization`: citizenship, sponsorship, clearance and export control read from the posting text with quotes, ported from the old rules and tests (145-posting gold set: same answers as the old app) | not yet reviewed |
| `feature/pay-from-text` | Pay read from the posting text when the board has none (54 test strings; gold set 140/140 right) | not yet reviewed |
| `feature/alert-emails` | Daily/weekly alert digests by email (worker task per person, plain text, lease checked before sending), one-click unsubscribe (hashed random tokens, 90 days, no GET), `careeros_notify` role for `digests_due()` and `unsubscribe_owner()`, access log drops query strings, migration 0008 (also lets the app rename profiles) | not yet reviewed |
| `feature/saved-searches` | Saved searches (`/api/v1/saved-searches`: filters as in search, daily/weekly, `notify` capped at 20 per workspace with an advisory lock, one `fast_lane` per workspace by a partial unique index), migration 0007 | not yet reviewed |
| `feature/quality-flags` | `quality_flags` on job cards: scam signs (fee, fake cheque, chat app, text-only interview, SSN/bank before offer, high pay for simple work, crypto/gift cards) as high, early ID request and always-open wording as check, each with the posting's quote; ported from Achyuth's old `legit.py` rules and tests (145-posting gold set: no false high, 3 of 3 scams found) | not yet reviewed |
| `feature/eligibility` | Fit part `eligibility`: the person's own work status (`Preferences.work_status`) against the posting's citizenship limit, job type (C2C/W2/1099/full-time/contract-to-hire), required clearance, export control and sponsorship, from Achyuth's old `workauth.py` table (`rules/work_status_us.json`, dated, "not legal advice") and tests; unknown = check, never match; a miss caps the score at 40 like an excluded employment type; weight 10 (fit-2) | not yet reviewed |
| `feature/workday-reader` | Workday boards (`https://<tenant>.wd<N>.myworkdayjobs.com/<site>`): list pages by POST through `safe_fetch` (which now allows POST with a JSON body, never redirected), 10 pages of 20, then one text request per job not stored yet; at most 60 requests and 90 s per read, 1 s apart; a cut or shifting list expires nothing; "Posted N Days Ago" becomes a day, "30+" stays unknown | not yet reviewed |
| `feature/extension-sign-in` | OAuth 2.1 for the browser extension (part 1): one public client `careeros-extension` (redirects from `CAREEROS_EXTENSION_REDIRECTS`, exact match), RFC 8414 metadata, backend consent page at `/oauth/authorize` (no JavaScript, strict CSP, CSRF form, Sec-Fetch-Site), codes (60 s, single use, PKCE S256 only), access tokens 15 min, refresh tokens 7 days rotating with reuse detection (reuse or revoke ends the whole grant), `with_token(scope)` bearer sign-in, `POST /api/v1/applications` takes a `jobs:save` token; only SHA-256 hashes stored; `careeros_auth` owns 5 new SECURITY DEFINER functions; migration 0009. Not yet: DPoP-bound refresh tokens, CIMD/DCR, MCP, Settings → Connected apps (the `oauth_grants` table already holds what it lists), `GET /applications/{id}/packet` | not yet reviewed |
| `feature/board-list` | `worker_main add-boards <file>` adds a JSON list of {company, url} boards (unknown sites skipped and listed); `infra/seed/boards.json` = 263 public company boards from the old CareerOS list (262 readable then; all 263 since `feature/more-boards` reads its Workable board) | not yet reviewed |
| `feature/job-capture` | `POST /api/v1/jobs/capture` (captureJob): a job from any page becomes a private job of the workspace (`owner_workspace_id`, source `capture`, key = SHA-256 of workspace + canonical link); public job with that link or an earlier capture is returned instead (200); page fields cleaned (no tags, no NUL, length caps; apply link only plain public http(s); dates only real, never in the future); facts from the same rules; company name kept as `company_as_given`, never a shared company row; cookie + CSRF or bearer jobs:save; migration 0010 (app may INSERT private jobs and their facts for its own workspace only). Not yet: reading the page itself (url only = 501), the 30/hour rate limit, 202 + task | not yet reviewed |

| `feature/encrypt-personal-data` | Encryption at rest (book data.md §6): master key `CAREEROS_DATA_KEY` (required, dev too; the app refuses to start without it or with a key other than the one that locked the stored keys), one data key per person in `user_keys` (wrapped by the master key with AES-GCM, `kek_id` names the master-key version), resume file + text and the `pref.work_status` value sealed with AES-256-GCM (fresh nonce, associated data = table.column + workspace + person + row), same-file check by an HMAC keyed from the person's data key instead of plain SHA-256; `worker_main encrypt-existing` seals rows from before (old rows stay readable until then), `worker_main shred-key <user-id> --yes` forgets a person's key (tombstone, never a fresh key); withdrawing the work status deletes every earlier status and consent version (restrictive DELETE policy on those two keys only); new no-login role `careeros_keys` owns `data_key_kek_ids()` and `plaintext_owners()` (IDs only); `cryptography` dependency; migration 0011 | not yet reviewed |
| `feature/fill-snapshot` | Contact details (`GET/PUT /api/v1/profiles/{id}/contact`) as `contact.*` profile facts, versioned like preferences, every value sealed with the owner's data key (same associated data as `pref.work_status`); phone only with `phone_consent` in the same request, phone null deletes its history; links checked with `check_link` (+ linkedin.com / github.com host for those two); `GET /api/v1/profiles/default/fill-snapshot` for the extension (cookie or bearer `fill:read` via new `signed_in_or_token`, `Cache-Control: no-store`): contact + sign-in email + one expected rate (C2C first), never work status or consents; migration 0012 (the restrictive DELETE policy also allows `contact.phone` and `contact.phone_consent`) | not yet reviewed |
| `feature/terms-acceptance` | Sign-up acceptance: `POST /api/v1/me/acceptance` (18 or older + current terms and privacy versions from settings), `MeOut.needs_acceptance`, and a gate in the shared sign-in dependencies (`signed_in`, `signed_in_write`, `with_token` and the two mixes) that answers 403 `acceptance_required` until accepted (only getMe, acceptTerms and signOut skip it); each answer is an append-only `consents` row (grantee `careeros`, purpose `age_18_or_older` / `terms` / `privacy`, the notice version); `users.age_confirmed_18` set only by `user_confirm_age_18()` (SECURITY DEFINER, owned by `careeros_auth`, can only set it, only for the signed-in person); migration 0013. Not yet: the legal log, language from the UI, revoking a consent, the consents list page | not yet reviewed |
| `feature/rate-limits` | Rate limits in Postgres: `rate_counters` (key = HMAC of limit name + IP / user id with a key derived from `CAREEROS_SECRET_KEY`, so no plain IP or email; fixed windows; counting stops at the limit; ended windows deleted 20 at a time by later calls, `SKIP LOCKED`); only `rate_hit()` touches it, a SECURITY DEFINER function owned by the new no-login role `careeros_limits` (the app may call it, never read or change the table); client IP from the connection, `X-Forwarded-For` only from `CAREEROS_TRUSTED_PROXIES` (default none; right-most untrusted hop; IPv6 counted per /64). Limits (settings `CAREEROS_LIMIT_*`): sign-in start 10/min per IP (429 `rate_limited`; the 3 links/hour per address stays a silent 202), sign-in verify 10/min per IP, `/oauth/token` 30/min per IP, checked before the refresh token is looked at (429 `slow_down`; no limit shared by all callers, so one attacker cannot block everyone's refresh), job capture 30/hour per person; all with `Retry-After`; migration 0014. Not yet: the general reads 120/min and writes 30/min per user, the other routes in the book's table, `RateLimit` headers, numbers in `rules/limits.json` | not yet reviewed |
| `feature/extension-dpop` | DPoP (RFC 9449) for the extension sign-in (part 2): a `DPoP` proof (ES256 only, signature, typ, no private key in the jwk, htm/htu, iat within 5 minutes, jti used once, ath on API calls) on the code swap binds the grant to the key thumbprint (`oauth_grants.jkt`); its tokens are `token_type` DPoP, each refresh needs a proof by the same key (a wrong or missing key is refused without spending the token or ending the sign-in), API calls need `Authorization: DPoP` + a proof, a bound token as Bearer is 401. `CAREEROS_OAUTH_REQUIRE_DPOP` (default false: no proof = Bearer grant as before; true = proofs required). Replay store `dpop_jtis` (SHA-256 of thumbprint + jti, 10 minutes, only `dpop_jti_use()` touches it). Migration 0015 (expand only: the 0009 functions stay, refusing bound grants). No server nonces | not yet reviewed |
| `feature/more-boards` | Workable (`https://apply.workable.com/<account>`: one GET of the widget API with `details=true`), Recruitee (`https://<company>.recruitee.com`: one GET of `/api/offers/`, published offers only) and SmartRecruiters (`https://jobs.smartrecruiters.com/<company>` or `careers.`: Posting API by offset, 100 a page, at most 10 pages = 1,000 jobs a read, inside the same 60 requests / 90 s budget; a cut, moving or capped list expires nothing; list only, so no job text yet; job link built as `jobs.smartrecruiters.com/<company>/<id>`); job links must stay on the ATS's own host (https, no user, no port, at most 2,000 characters) or the job is dropped; created dates are not posting dates; a bare list where an object is expected is refused | not yet reviewed |
| `feature/requisitions` | Copies of one job join one `requisitions` row (book names: `requisitions`, `jobs.requisition_id`), only on proof, ported from the old `requisitions.py` rules and tests: the same requisition id for the same employer (an agency's "end client: X" counts as X), the same page or apply link (cleaned, `utm_*` dropped, a bare site link never counts) for the same employer, or the same Greenhouse/Lever/Ashby posting read from a link. Two postings on one board never join; a posting that states several requisition ids proves nothing by them; a posting matching two requisitions joins neither; title + place alone never links. Linked at ingest (new, changed, and old unlinked jobs); the keys are kept in `jobs.proof_keys`. A private job never joins (CHECK). The requisition keeps the earliest `first_seen_at`; `repost_count` +1 when it comes back after every copy closed. `JobCard.requisition` {id, copies, first_seen_at, repost_count}; search unchanged; migration 0016. Not yet: possible-duplicate suggestions (title + place, similar text), `GET /requisitions/{id}`, `requisition_vendors`, end-client columns, LSH (CO-ING-13), a lock per key (two reads at once may split one opening, never merge two) | not yet reviewed |
| `feature/applications-export` | `GET /api/v1/applications/export.csv`: every application of the workspace as a CSV file Excel opens (BOM, CRLF, the csv module for quoting; 11 columns: title, company, stage, saved / applied / last change in UTC, workplace, pay as text, tax terms, job and apply links), newest change first; cells starting with = + - @ tab CR LF get a leading ' (the old app's `excel_value` rule); `Cache-Control: no-store`; no row cap (the old workbook had none). Not yet: the book's `GET /export.xlsx` with every CO-XLS-01 column (source, posted date, employment type, fit, resume version, contacts, notes, RTR), recent-sign-in check for exports, the person's own time zone | not yet reviewed |
| `feature/sources-list` | `GET /api/v1/sources/health` (listSources): every public board with company, reader, tier, ok/failing/paused, last good read, next read, active and new-today public job counts, fail count and the failure code in plain English (wording ported from the old app's `plain_reason`; unknown codes become "the last read failed", never the code); one SQL query, no paging yet | not yet reviewed |

Branch SHAs move when a lower branch is fixed; `git branch -v` shows them. Rebase the stack with
`git rebase --update-refs origin/main` from the top branch; fix a lower commit with
`git commit --fixup=<sha>` then `GIT_SEQUENCE_EDITOR=true git rebase -i --autosquash --update-refs feature/db-layer`.

## How to run

```
make setup && make db          # Homebrew Postgres 18 on :5433; creates roles + the dev database, migrates
make api                       # API on :8000 (CAREEROS_ENV=dev; sign-in links land in apps/api/.outbox/)
cd apps/api && uv run python -m careeros_api.worker_main add-board https://jobs.lever.co/<slug> --company "Name"
cd apps/api && uv run python -m careeros_api.worker_main add-board https://<tenant>.wd5.myworkdayjobs.com/<site> --company "Name"   # Greenhouse, Lever, Ashby, Workday, Workable, Recruitee and SmartRecruiters links work
cd apps/api && uv run python -m careeros_api.worker_main add-boards ../../infra/seed/boards.json   # 263 public boards at once
cd apps/api && uv run python -m careeros_api.worker_main scheduler   # queues due boards
cd apps/api && uv run python -m careeros_api.worker_main worker      # reads them
cd apps/api && uv run python -m careeros_api.worker_main encrypt-existing   # once after migration 0011: seals old plain rows
cd apps/api && uv run python -m careeros_api.worker_main shred-key <user-id> --yes   # crypto-shredding: cannot be undone
git add -u && make check       # the gate; stage first (the contract check diffs the index); add new files by name
```

Every process (API and worker, dev too) needs `CAREEROS_DATA_KEY`: 32 random bytes in base64, made once with
`python -c 'import base64,os; print(base64.b64encode(os.urandom(32)).decode())'` and kept in `.env` (never in git).
Losing it, or changing it, makes every stored resume and work status unreadable; keep a copy in a password manager.
Migration 0011 needs the role `careeros_keys` and migration 0014 the role `careeros_limits`: run `infra/db/roles.sql` again (`make db` does) before `make migrate`.

Set `CAREEROS_ALLOWED_EMAILS` (founders only) in `.env`. Browser extension: set `CAREEROS_EXTENSION_REDIRECTS` to the extension's exact redirect address, e.g. `https://<extension-id>.chromiumapp.org/cb` (comma-separated for several; empty = the extension cannot sign in), and `CAREEROS_API_URL` to the public address (it is the OAuth issuer). The consent page needs the web app's session cookie, so `/oauth/*` must be served on the same origin as the web app (one origin, as in production). Alert emails use `CAREEROS_PUBLIC_URL` (web app) and `CAREEROS_API_URL` (this API, for one-click unsubscribe). Before real sending: SPF, DKIM (signing both List-Unsubscribe headers) and DMARC on the sending domain, and a postal address in the footer (CAN-SPAM) before any non-founder gets digests. Outside dev the API needs `CAREEROS_SECRET_KEY` and SMTP settings.

**Owner keeps `CAREEROS_DATA_KEY` in a password manager; losing it loses resumes and work status** (they are sealed with it).

## Hard gate before any non-founder account

- Done on `feature/encrypt-personal-data`: resumes and work status encrypted at rest, crypto-shred step, withdrawal deletes the status history. Still open for crypto-shredding to reach backups: keep `user_keys` outside the main database backups, or keep the master key in a KMS and destroy old versions after the backup window (book data.md §6, "Backups hold the key too"); today `user_keys` is in the main database. Account deletion must call the shred step (no account deletion yet).
- Extension sign-in: an absolute lifetime for each OAuth grant (refresh tokens restart their 7 days at every rotation) and "Sign out everywhere" revokes extension grants too. DPoP binding is built on `feature/extension-dpop`; still open: the extension must send proofs, then set `CAREEROS_OAUTH_REQUIRE_DPOP=true` (until then plain Bearer sign-ins are still allowed).
- Done on `feature/rate-limits`: rate limits on `POST /oauth/token` (per IP) and `POST /jobs/capture` (30 per hour per user); per-IP sign-in rate limit (start and verify). Before launch, set `CAREEROS_TRUSTED_PROXIES` to the proxy's addresses, or every caller counts as the proxy's one address.
- Browser-bound magic links, Origin check when Sec-Fetch-Site is missing.

## Open blockers

- Pushing and opening PRs is blocked by the permission system until the owner allows it; nothing is on GitHub yet.
- `short_id` on applications needs a per-workspace counter (book: "Achyuth to confirm").
- Google sign-in waits for the owner's Google OAuth client.

## Known shortcuts (tracked)

- Rate limits use fixed windows: around a window's edge up to twice the limit can pass (10 at 12:00:59 + 10 at 12:01:00).
- Search uses ILIKE and an exact count; switch to the `job_search` table before ~100k jobs.
- No per-host token bucket (`host_buckets`); one board per task is enough for the founders.
- Applications are keyed on `job_id` until `requisitions` exist.

## Next (port order agreed 9 Dec)

Achyuth's old app (`careeros-achyuth-backend`) has good rules and tests; take the rules and tests, rewrite the
storage code (Postgres, `%s`, `scoped_tx`, no module-level per-user settings). Order:

0. Gold set: 145 labelled fictional postings are in `apps/api/tests/fixtures/job_texts.json` and gate tax terms
   (precision >= 0.95, no refusal read as allowed). Next: the 205-posting holdout as a measurement only.
1. Tax terms: also read the title; "USC/GC only" wording; employment type from the text when the board has no field.
2. Who posted it (staffing agency or direct employer): old `posting_signals.org_type` + `rules/org_signals.json`
   as a job fact; set `companies.kind` only from the name lists.
3. Work-authorization fact (sponsorship, citizenship, clearance, export control) with "Not legal advice".
4. Skill synonyms into fit.
5. Quality flags (repost, old, evergreen) and scam flags.
6. Dedupe via a `requisitions` table (proof only). Done on `feature/requisitions`.
7. Workday reader (POST paging through `safe_fetch`). Done on `feature/workday-reader`.
8. Work-status verdict in fit (reads the profile and an injected clock, never global config).

Also: re-enrich old jobs when the rules version changes; a new pay parser with its own test table; alert digest
emails with one-click unsubscribe; resume parsing into facts (needs an AI key); Google sign-in; founders' Gmail.
