# CareerOS

Multi-user job-search product. Plan, requirements and design: the architecture book
([careeros-labs/careeros-architecture](https://github.com/careeros-labs/careeros-architecture)).

| Folder | What | Owner |
|---|---|---|
| `apps/api` | Python 3.14 + FastAPI backend | Achyuth |
| `apps/web` | React 19 + React Router v8 web app (SPA) | Phanindra |
| `packages/schema/openapi.json` | The API contract, generated from FastAPI | both approve |
| `infra/` | Local and deploy setup (runbook: `docs/deploy.md`) | Achyuth |
| `docs/decisions/log.md`, `docs/specs/` | Decisions and 1-page slice specs | both |

## Start
1. Tools: uv, pnpm 12, Node 24, `age` (`brew install age`; the backup test uses it), Homebrew `postgresql@18` running on port 5433 (`brew services start postgresql@18`).
2. `make setup` then `make db`.
3. `make api` (http://127.0.0.1:8000/api/v1/health) and `make web` (http://localhost:5173).
4. Before every commit: `make check`. AI agents: read `AGENTS.md` first.

How a change gets into `main` (branches, checks, pull requests, review): [CONTRIBUTING.md](CONTRIBUTING.md).

The web app has no separate Money page: offers and contracts are tabs of their application, and pay floors are on Me.
