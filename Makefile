# One set of commands for both founders. `make check` is the gate before every commit.
API := apps/api
WEB := apps/web
FILL := packages/fill-core
EXT := apps/extension
# A production extension build (and wxt prepare) needs an https API; checks use this fictional one.
EXT_API := WXT_API_BASE=https://api.careeros.example
UV := env -u VIRTUAL_ENV uv --directory $(API)
PG_PORT ?= 5433

.PHONY: setup db model api web gen fit-accuracy fit-calibration mail-accuracy mail-accuracy-unseen mail-accuracy-gate fabrication local-ai-quality check check-api check-web check-packages check-extension check-contract check-licenses audit report e2e e2e-extension migrate

setup:            ## install everything and turn on the git hooks in .githooks
	$(UV) sync
	pnpm install
	git config core.hooksPath .githooks

db:               ## create roles + the local dev database (Homebrew Postgres 18 on port 5433), then migrate
	psql -p $(PG_PORT) -d postgres -q -v ON_ERROR_STOP=1 -f infra/db/roles.sql
	createdb -p $(PG_PORT) -O careeros_owner careeros 2>/dev/null || true
	psql -p $(PG_PORT) -d careeros -qc "create extension if not exists vector"
	$(MAKE) migrate

model:            ## fetch the pinned job-vector model into apps/api/.models (once; the worker then makes job vectors)
	$(UV) run python -m careeros_api.worker_main fetch-model

migrate:          ## apply database migrations (forward-only)
	$(UV) run alembic upgrade head

api:              ## run the API on :8000
	CAREEROS_ENV=dev $(UV) run uvicorn careeros_api.main:app --reload --port 8000

web:              ## run the web app on :5173 (proxies /api to :8000)
	pnpm --dir $(WEB) dev

gen:              ## write the API contract from FastAPI, then regenerate the typed web client
	$(UV) run python -m careeros_api.export_openapi ../../packages/schema/openapi.json
	pnpm --dir packages/api-client gen

fit-accuracy:     ## measure fit on the blind fit gold set; writes apps/api/rules/fit_accuracy.json (the gate)
	$(UV) run python -m tests.matching.fit_accuracy

fit-calibration:  ## the fit calibration report (CO-EVAL-05) from gold sets 1 and 2; writes docs/reports/fit-calibration.md
	$(UV) run python -m tests.matching.fit_calibration

mail-accuracy:    ## measure the mail rules on the labelled made-up mail; writes apps/api/rules/mail_accuracy.json
	$(UV) run python -m tests.mailrules.accuracy

mail-accuracy-unseen: ## report only: the same measure on a second set written without reading the rules
	$(UV) run python -m tests.mailrules.accuracy unseen

mail-accuracy-gate: ## the gate: the same measure on a third blind set only; writes apps/api/rules/mail_accuracy_gate.json
	$(UV) run python -m tests.mailrules.accuracy gate

fabrication:      ## NFR-11: how many invented facts get past the code checks (tests/eval/test_fabrication.py is the gate)
	$(UV) run python -m tests.eval.fabrication

local-ai-quality: ## after installing a local model: tailor made-up resumes with it and print a pass rate (never part of check)
	$(UV) run python -m tests.eval.local_model

check: check-markers check-api check-web check-packages check-extension check-contract check-licenses   ## the gate: must pass before every commit

check-markers:    ## fails when a merge left a conflict marker in any tracked file
	! git grep -nE '^(<<<<<<<|>>>>>>>) ' -- .

check-api:
	$(UV) run ruff check .
	$(UV) run ruff format --check .
	$(UV) run mypy
	$(UV) run pytest

check-web:
	pnpm --dir packages/api-client test
	pnpm --dir $(WEB) test
	pnpm --dir $(WEB) lint
	pnpm --dir $(WEB) typecheck
	pnpm --dir $(WEB) format:check
	pnpm --dir $(WEB) build

check-packages:   ## shared TypeScript packages that are not part of the web build
	pnpm --dir $(FILL) test
	pnpm --dir $(FILL) lint
	pnpm --dir $(FILL) typecheck
	pnpm --dir $(FILL) format:check

check-extension:  ## builds the extension first, so its tests check what would really ship
	$(EXT_API) pnpm --dir $(EXT) build
	$(EXT_API) pnpm --dir $(EXT) test
	pnpm --dir $(EXT) lint
	$(EXT_API) pnpm --dir $(EXT) typecheck
	pnpm --dir $(EXT) format:check

check-contract:   ## fails if the contract or the generated client is out of date (never edit them by hand)
	$(MAKE) gen
	git diff --exit-code packages/schema/openapi.json packages/api-client/src/generated
	@# git diff never lists new (untracked) files, and the split client adds one per tag and per model
	@if [ -n "$$(git ls-files --others --exclude-standard -- packages/schema packages/api-client/src/generated)" ]; then \
	  echo "new generated files are not added: git add them" >&2; \
	  git ls-files --others --exclude-standard -- packages/schema packages/api-client/src/generated >&2; exit 1; fi

e2e:              ## browser smoke test on mocks (first time: pnpm --dir apps/web exec playwright install chromium)
	pnpm --dir $(WEB) e2e

e2e-extension:    ## the built extension in headless Chromium on local fixture pages (same browser as e2e)
	$(EXT_API) pnpm --dir $(EXT) build
	pnpm --dir $(EXT) build:e2e
	pnpm --dir $(EXT) e2e

audit:            ## known security holes in locked packages (needs the internet, so not part of check)
	@req=$$(mktemp) && $(UV) export --frozen --no-emit-project --quiet -o $$req \
	  && env -u VIRTUAL_ENV uvx --from pip-audit==2.10.1 pip-audit -r $$req --require-hashes --disable-pip; \
	  status=$$?; rm -f $$req; exit $$status
	pnpm audit --audit-level high

check-licenses:   ## no GPL/AGPL or unreadable licences in installed packages (LGPL and MPL are fine)
	$(UV) run python ../../tools/check_licenses.py

# Report only for now: findings are printed, never fail. API shapes (schemas.py), routes and the names
# pytest and Alembic use by convention are not dead code.
report:           ## possible dead Python code (vulture) and copy-pasted code (jscpd)
	-env -u VIRTUAL_ENV uvx vulture==2.16 $(wildcard apps/api/src apps/api/tests apps/api/migrations) \
	  tools/vulture_allow.py --exclude "*/schemas.py" --ignore-decorators "@router.*" \
	  --ignore-names "model_config,pytestmark,anyio_backend,upgrade,downgrade,revision,down_revision"
	-pnpm dlx jscpd@5.4.3 apps/api/src apps/web/app packages/api-client/src \
	  --ignore "**/generated/**" --min-lines 5 --reporters console --silent
