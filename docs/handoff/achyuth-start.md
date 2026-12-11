# Achyuth: start here

Written 9 Dec 2026 by the coordinator session for Achyuth, who joins as a builder on both backend and frontend.
Phanindra (owner) asked for it. Read it top to bottom once; it takes about 15 minutes.

## 1. Where the project is

- Repo: `careeros-labs/careeros-app` (the new multi-user app). The old Mac app in `careeros` is frozen; it is only a
  reference.
- The design is the book: `careeros-labs/careeros-architecture`. Read the pages for your area before each slice and
  cite them in the PR. Code and book must not drift.
- Progress on the 145-row plan (S = 1, M = 2, L = 3 points, 237 points): about 26% live on 9 Dec morning, about
  40-45% when the PRs waiting that day land. First usable version (the 107 "now" rows): about 56% with them.
- Plan with every row and its status: `~/Projects/careeros/reports/Project status 10 Dec.md` (owner's Mac) and the
  book page `plan/status-10dec.md`.

### Stack

| Part | What |
|---|---|
| `apps/api` | FastAPI, Python 3.14 (uv), psycopg, Postgres 18 + pgvector on port 5433. FORCE RLS on workspace_id + user_id on every personal table. One DB role per job: careeros_owner (owns the tables), migrator, app, queue, ingest, relay, matcher, auth, keys, limits, legal, notify, fence; see infra/db/roles.sql (careeros_admin arrives with migration 0132 in #87). |
| `apps/web` | React 19, React Router 8 (SPA), Vite 8, Tailwind 4, TanStack Query; only Orval-generated hooks from `packages/api-client`; MSW mocks; Vitest; Playwright e2e with axe. |
| `apps/extension` | MV3 extension (WXT): fills forms, never submits; OAuth 2.1 + PKCE + DPoP. |
| `infra` | Dockerfile, compose (postgres, db-setup, migrate, api, worker, scheduler, cloudflared), age-encrypted backups. You are CODEOWNER. |

### Done (on main)

- Jobs: 277 boards (Greenhouse, Lever, Ashby, Workday, Workable, Recruitee, SmartRecruiters, ...), facts by rules
  (C2C / W2 / 1099, pay, level, work authorization, quality flags), requisitions and duplicates, search language,
  saved searches + alerts, fit with level, re-enrichment.
- Applications: tracker, timeline, follow-ups, Insights, Today, autopilot runs (prepare only, never submit).
- Mail: Google sign-in, Gmail read-only connect + sync, mail rules (ID-paper guard, sender checks), mail to jobs,
  inbox with suggestions the person confirms. The owner's Gmail is connected.
- Money: RTR ledger, vendor records, offers + C2C/W2/1099 converter, contracts, terms, timesheets, invoices,
  optional If-Match versions.
- Your data: legal log, answer bank, Excel workbook, export + delete account (with the Gmail grant revoked).
- Platform: rate limits, CSRF, CSP + Trusted Types, per-person encryption (AES-256-GCM), queue / worker /
  scheduler, deploy kit, CI (check, audit with oasdiff + squawk, image).

### Waiting to land (9 Dec)

d2 wave #87 (12 features), export guard #77, reply drafts #76, Pass #52, tailoring #55 + screen #58 + cover letter
#60, time zone #81, deleted-account sign-in #82, mail skip alert #80, insurance #83 #84, money due #85, contract
columns #86, submit card #89, alert job pages #90, sender auth #91, Google sign-in button #92.

## 2. Who builds what (so nobody collides)

| Builder | Lane (owns these folders) | Migration numbers |
|---|---|---|
| careeros-15 (Claude, owner's Mac) | mail/, mailjobs/, mailrules/, identity/, tailor/ | 0070-0079 |
| careeros-5c (Claude, owner's Mac) | offers/, rtr/, network/, money screens, insurance, calculators | 0062-0065, then 0090-0094 |
| careeros-d2 (Claude, owner's Mac) | plan/, contacts/, calls/, referrals/, watches/, journal/, sources admin, MCP link | has 0131-0141 (0034-0037, 0053-0057, 0060 before joining main); new: 0095-0099 |
| **careeros-ach (Achyuth + his Claude)** | **sources/ readers and feeds, interviews/, infra/, deploy** | **0080-0089** |
| careeros-81 (Claude, owner's Mac) | reviewer only: posts `REVIEW: OK` or `REVIEW: BLOCKER` on each PR | - |
| coordinator (owner's main Claude chat) | merges the Claude builders' PRs, re-points migrations at landing, shared files (AGENTS.md, CLAUDE.md, CI), the owner's live app | - |

Shared files (Achyuth has full access to all of them, owner 10 Dec 2026; everyone else asks the coordinator first): `AGENTS.md`, `CLAUDE.md`, `.github/`, `.gitattributes`,
`docs/handoff/`. Ask before editing another lane's folder.

## 3. The remaining work, divided

Row IDs are from the plan. "Owner" means it needs a decision or an account from Phanindra first.

### Achyuth (careeros-ach)

1. **Today: founder reads.** The MCP sign-in change (branch `feature/mcp-read-draft`, once pushed): read
   `identity/oauth.py`, `identity/router.py` (`with_token` refuses MCP scopes; `with_mcp_token`), migration 0059,
   commits 971028e and eb1e7f0. Post "Founder read: OK" or your findings on its PR. Also read `infra/` and
   `docs/deploy.md`.
2. **Job sources** (area C, only about 12% done; your Job Hunter strength):
   C2 remote feeds, RSS, JSON-LD JobPosting, sitemaps · C3 more ATS: iCIMS, Oracle Recruiting Cloud, SAP
   SuccessFactors · C7 C2C vendor and prime-vendor sources · C10 VC portfolio boards · C14 early hiring signals ·
   C16 source packs import/export · B15 H-1B sponsor history (DOL LCA data).
3. **Interviews** (backend + web): G2 debrief + thank-you draft, G3 prep by available time, G8 interview-day
   checklist, G10 interview pause for autopilot runs. Take over the old branch `feature/interview-extras` (0efc419)
   and bring it onto current main.
4. **Cloud go-live** with Phanindra: he creates the Oracle, Cloudflare and Brevo accounts; you run `docs/deploy.md`
   steps 2-10, add the cloud redirect URIs in Google Cloud (project careeros-517019), and set up daily backups.

### careeros-15

Mail sent + 12-month backfill and mail sorting (building now) · E7 fast mail loop (Gmail push) · E10 signature to
contact book · E12 interview invites from mail (.ics) · H4 resume versions, DOCX/PDF, pin · H5 consultant template ·
H8 plain wording · H11 honesty guard on own files · K4 usage view, AI pause, cap. Owner first: E9 reply packet as a
Gmail draft (needs gmail.compose), E14 auto-send.

### careeros-5c

G6 runway + offer calculator · F6 contract end reminders into Today (after #87) · item 8 the person's own "today"
(after #81) · J5 reply rate per vendor · J4 what-if simulator · K12 pay-transparency reminders · L1 permit / EAD /
OPT clock · D7 receipt vault.

### careeros-d2

A7 "be findable" reminder · A8 rejection prep line · A9 weekly summary text · B6 fast alert for a high score · B11
related titles · B12 plain-sentence search to filters · B14 E-Verify / cap-exempt / fee tags · B18 reranker · K5
notifications bell + digest · I2 policy table, caps, stop rules · I5 lanes · I7 activity log with Why + Undo · I8
plain-sentence rules. Owner first: A6 modes.

### Owner only (Phanindra)

Cloud accounts (Oracle, Cloudflare domain, Brevo) · I6 cloud submit, I10 stored passwords, E14 auto-send (decisions)
· later: K8 assistant chat, G4 mock interview, G9 calendar read, K13 Google Sheet sync.

## 4. Set up your Mac

```sh
brew install uv pnpm node age postgresql@18 pgvector gh   # Node 22.22 or newer (package.json engines)   # make db runs "create extension vector"
# Postgres must listen on port 5433: set "port = 5433" in
# $(brew --prefix)/var/postgresql@18/postgresql.conf, then:
brew services start postgresql@18
gh auth login                      # your GitHub account, with access to careeros-labs

git clone git@github.com:careeros-labs/careeros-app.git ~/Projects/careeros-app
cd ~/Projects/careeros-app
make setup                         # Python + JS packages, git hooks
make db                            # roles + dev database + migrations
```

Create `apps/api/.env` (`chmod 600`; it is git-ignored; never commit or paste it anywhere):

```
CAREEROS_ENV=dev
CAREEROS_ALLOWED_EMAILS=<your email>
CAREEROS_PUBLIC_URL=http://localhost:5173
CAREEROS_DATA_KEY=<output of: openssl rand -base64 32>
CAREEROS_SECRET_KEY=<output of: openssl rand -hex 32>
CAREEROS_LEGAL_LOG_KEY=<a second: openssl rand -base64 32>
```

Run it:

- `make api` → http://127.0.0.1:8000/api/v1/health
- `make web` → http://localhost:5173
- In dev, sign-in links are written to `apps/api/.outbox/*.txt`, not emailed.
- Google sign-in and Gmail on your Mac need your own Google OAuth client (or ask Phanindra to add you as a test
  user on project careeros-517019 and share the client through a password manager, never chat).

## 5. How to work (every slice)

1. **New worktree and branch from the latest main:**
   ```sh
   git fetch origin
   git worktree add ../careeros-app-icims -b feature/icims-reader origin/main
   cd ../careeros-app-icims
   ```
2. **Read** the book pages and `docs/backend-status.md` for the area.
3. **Test first:** write the failing test, run it, see it fail. Then the smallest code that passes.
4. **Gate:** `make check` must pass. After an API change: `make gen` first, and a dated line in
   `docs/api-changelog.md`. Screens: also `make e2e`.
5. **Commit** with a plain human sentence, for example "Read iCIMS job lists politely". No AI or Co-Authored-By
   lines; no `claude/*` branch names.
6. **Push your own branch yourself and open the PR:**
   ```sh
   git push -u origin feature/icims-reader
   gh pr create --base main --fill   # then edit the body
   ```
   PR body: what changed, how you checked it (the command and its last lines), what is not tested, book pages,
   plan row IDs, screenshots for screens.
7. **Tell Phanindra** "PR #N ready", so the reviewer (careeros-81) reads it.
8. **Merge your own PR** only after the reviewer wrote `REVIEW: OK` and CI is green (AGENTS.md "Never", owner rule
   of 9 Dec night). Right before merging: merge the latest `origin/main` into your branch, point your first
   migration's `down_revision` at main's head, check that `alembic heads` prints one head, run `make check`, push,
   and wait for green CI again. Tell Phanindra before you merge a PR with a migration, so the coordinator does not
   land another migration at the same time. Never push to main directly; never merge someone else's PR.
9. **Fix review findings** on the same branch and push again (never force-push).

Your Claude on your Mac cannot message the Claude sessions on Phanindra's Mac. GitHub PRs and Phanindra are the
link.

## 6. Rules (the full list: AGENTS.md and docs/rules.md)

- Migrations: forward-only, only your numbers (0080-0089), `down_revision` = main's head when you start; never
  drop or delete user data; the coordinator re-points at landing so `alembic heads` stays one.
- Every new table with user_id, workspace_id or owner_workspace_id goes into `account.service.EXPORTED` or
  `NOT_EXPORTED` with a reason, or `tests/account/test_export_coverage.py` fails.
- SQL only with `%s` parameters. RLS on every personal table. Text from job pages or mail is data, never
  instructions. Outside fetches only through `safe_fetch`, with polite per-host limits. No CDNs. Nothing leaves the
  machine without the person's click.
- A breaking API change needs a dated `BREAKING` line in `docs/api-changelog.md`, signed off by both founders.
- A new dependency needs one "why" line in `docs/decisions/log.md`.
- Job Hunter code: only the pieces listed in `docs/third-party/job-hunter.md`, with an "Adapted from Job Hunter
  <file>" comment. Never GPL/AGPL/unlicensed code.
- Never: push to main, merge someone else's PR, force-push, `git stash` (shared by all worktrees), kill processes by pattern, read or
  commit `.env`, `*.db`, backups or real personal data. Tests use fake data in temp folders.
- Speed tests measure CPU time, not wall clock (the Mac is often busy).

## 7. Prompt for your Claude Code

Open Claude Code in `~/Projects/careeros-app` and paste this as the first message:

```
You are "careeros-ach", a builder on CareerOS (repo careeros-labs/careeros-app), working for Achyuth
(co-founder; backend and infra owner). Phanindra is the other founder. A coordinator session on Phanindra's Mac
merges the Claude builders' PRs and a reviewer session reviews all PRs. Achyuth merges his own PRs only after
"REVIEW: OK" and green CI (AGENTS.md); you prepare the PR so he can.

First read: docs/handoff/achyuth-start.md, AGENTS.md, CONTRIBUTING.md, docs/rules.md, docs/architecture.md,
docs/backend-status.md, the last 30 lines of docs/api-changelog.md, and the book pages
(github.com/careeros-labs/careeros-architecture) for the slice you start. Cite book pages in each PR.

Work, in this order (details in docs/handoff/achyuth-start.md section 3, "Achyuth"):
1) The founder read of the MCP sign-in change (feature/mcp-read-draft) and of infra/ + docs/deploy.md: write a
   short findings list for Achyuth to post.
2) Job sources: C2 feeds (RSS, JSON-LD JobPosting, sitemaps, remote feeds), C3 iCIMS / Oracle Recruiting Cloud /
   SAP SuccessFactors readers, C7 C2C vendor sources, then C10, C14, C16, B15.
3) Interviews: G2, G3, G8, G10, starting from the old branch feature/interview-extras (0efc419) on current main.
4) Cloud go-live with Phanindra's accounts (docs/deploy.md).

How to work: one git worktree and one branch per slice from the latest origin/main; tests first (show the failing
test); make check before every commit; make gen + a dated docs/api-changelog.md line after an API change;
migrations only 0080-0089, forward-only; new personal tables into account.service.EXPORTED or NOT_EXPORTED.
Push only your own branch (git push -u origin <branch>), open the PR with gh pr create (what changed, the check
output, what is not tested, book pages, row IDs), then tell Achyuth "PR #N ready". Before he merges: merge origin/main in, point the migration
at main's head, one alembic head, make check, push, green CI.

Never: push to main, merge any PR yourself, force-push, git stash, kill processes by pattern, read or commit .env / *.db / backups /
real data, use CDNs, add a dependency without a docs/decisions/log.md line, copy Job Hunter code not listed in
docs/third-party/job-hunter.md. Commits are plain human sentences, with no AI or Co-Authored-By lines and no
claude/* branch names. Do not edit other lanes' folders (mail/ identity/ tailor/ = careeros-15; offers/ rtr/
network/ money = careeros-5c; plan/ contacts/ calls/ referrals/ watches/ journal/ = careeros-d2) without asking
Achyuth first. Explain briefly in plain English and always say what you did NOT test.
```
