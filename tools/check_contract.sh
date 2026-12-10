#!/usr/bin/env bash
# Compare the API contract with the branch it will merge into, and fail on a breaking change.
# CI runs it on every pull request; locally it needs oasdiff on PATH (brew install oasdiff).
set -euo pipefail

base=$(git merge-base "${1:-origin/main}" HEAD)
contract=packages/schema/openapi.json
changelog=docs/api-changelog.d # one fragment file per PR; docs/api-changelog.md is only the history

if git diff --quiet "$base" HEAD -- "$contract"; then
  echo "API contract unchanged."
  exit 0
fi
if [ -z "$(git diff --diff-filter=A --name-only "$base" HEAD -- "$changelog")" ]; then
  echo "The API contract changed: add a NEW file $changelog/<short-name>.md with a dated line." >&2
  exit 1
fi

old=$(mktemp)
trap 'rm -f "$old"' EXIT
git show "$base:$contract" > "$old"
rc=0
oasdiff breaking "$old" "$contract" --fail-on ERR || rc=$?
if [ "$rc" -eq 0 ]; then
  exit 0
fi
if [ "$rc" -ne 1 ]; then # 1 means "breaking"; anything else means oasdiff could not compare
  echo "oasdiff could not compare the contracts (exit $rc)." >&2
  exit "$rc"
fi
# A breaking change is allowed only when a new changelog entry says so out loud.
if git diff "$base" HEAD -- "$changelog" | grep -q '^+- [0-9-]* BREAKING'; then
  echo "Breaking change accepted: $changelog has a BREAKING line."
  exit 0
fi
echo "Breaking API change. Add a new /api/v2 path, or a dated BREAKING line in $changelog" \
  "that both founders sign off in the PR." >&2
exit 1
