## What changed and why

<!-- 2-3 plain sentences. -->

## Book pages and requirement IDs

<!-- Book pages read for this change, requirement IDs (CO-...) and the spec: docs/specs/<slice>.md -->

## How I checked it

- [ ] `make check` passed. Command and last lines:

```
(paste here)
```

- [ ] New logic has a test that failed first
- [ ] New endpoint: an auth-required test and a "user A cannot read or change user B" test
- [ ] Screens: loading, empty, error and "no permission" states; keyboard and screen reader checked

## Not tested

<!-- What this PR does not test, and why. "Nothing" only if that is true. -->

## Screenshots

<!-- UI changes only: before and after, fictional data only. Otherwise delete this section. -->

## Size and scope

- [ ] At most ~400 changed lines (generated code not counted), or a line on why it cannot be split
- [ ] Touches only my folders, or names the other owner as a reviewer
- [ ] Contract change: both founders asked to review; a new file docs/api-changelog.d/<name>.md
- [ ] Migration: forward-only, Squawk clean, no user data dropped

## Safety

- [ ] Nothing leaves the system without the user's rule or click
- [ ] No secrets and no real personal data in code, logs, tests or screenshots
- [ ] New dependency: a "why" line in docs/decisions/log.md

## Flag

Behind flag: `...` (or "none: small change")
