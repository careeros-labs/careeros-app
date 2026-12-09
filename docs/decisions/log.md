# Decision log

One dated line per decision. Bigger decisions get an ADR file next to this log. The full decision list lives in the
architecture book: careeros-labs/careeros-architecture, plan/decisions.md.

- 2026-12-09 Owner: start the new repo careeros-app (monorepo: apps/api, apps/web, packages/schema). Old repo stays as history; old code may be ported only when it meets a requirement, with tests (O-9DEC-3).
- 2026-12-09 Owner: frontend = React 19 + React Router v8 in SPA mode, served by FastAPI on one origin (D15).
- 2026-12-09 Local dev database = Homebrew PostgreSQL 18 on port 5433 (no Docker on the founders' Macs yet); CI uses a Postgres 18 + pgvector container.
- 2026-12-09 Dependencies (why): fastapi + uvicorn (API, D15/stack), pydantic-settings (config from env), httpx (tests + outbound HTTP), pytest (tests), ruff (lint + format), mypy (types); react, react-router, vite, typescript (web, D15).
- 2026-12-10 Dependencies (why): @tanstack/react-query (all server data in one cache, D-F client rules), orval (generates typed hooks from packages/schema/openapi.json so nobody hand-writes fetch), vitest in packages/api-client (tests the one shared fetcher). pnpm allowBuilds: esbuild only (it downloads its native binary).
- 2026-12-09 Dependencies (why): pip-audit 2.10.1, run with `uvx` at a pinned version (not added to uv.lock), checks the locked Python packages for known security holes; `pnpm audit` does the same for the web packages. Both run in `make audit` and in their own CI job, outside `make check`, because they need the internet.
- 2026-12-09 Owner (night, own words: "continuously work… do not wait for me"; in the reviewer chat, about 02:00 CST, to "Do you allow this temporary rule until you are back?" he chose "Yes, allow it (Recommended)", and to "should I also build parts of the product myself?" "Yes, build too (Recommended)"): INTERIM merge rule until the owner reviews it: a builder merges its own PR after CI green + the reviewer chat's "REVIEW: OK" with no blocker. Owner decisions he did not answer are taken by the builders from the book's defaults and listed in docs/questions.md.
- 2026-12-09 Coding rules: docs/rules.md (short) and the architecture book build/rules.md (full, with sources). Disagreements between the two research sets resolved there (§10).
- 2026-12-09 Owner (night, own words): "the codes need to look like human written … from file names to anything … branch names". Rule added as docs/rules.md §7a.
- 2026-12-09 Dependencies (why): gitleaks 8.30.1 (MIT) scans every commit for leaked secrets in the CI audit job. CI downloads the release binary and checks its SHA-256; the gitleaks GitHub Action is not used because it needs a paid license for organization repos.
- 2026-12-09 Supply chain: GitHub Actions pinned by commit SHA (with the version in a comment), and `make check` runs tools/check_licenses.py, which blocks GPL, AGPL and unreadable licences and allows LGPL (psycopg) and MPL-2.0 (pathspec, axe-core, DOMPurify). No new dependency: it reads Python package metadata with the standard library and web licences with `pnpm licenses list`.
