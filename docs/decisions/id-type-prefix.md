# Ids stay plain UUIDs: no type prefix for now (CO-FND-13)

Status: proposed (10 Dec 2026). Decide again only when one of the triggers below happens.

## The question

CO-FND-13 (careeros-architecture `product/requirements.md`) asks for UUIDv7 ids "shown as strings
with a type prefix (`job_…`)", like Stripe's `cus_…`. The ids are already UUIDv7
(`DEFAULT uuidv7()` in every table since migration 0001). Only the prefix is missing.

What a prefix gives: a person or a support log can tell what an id is ("job_01933…" is a job), and
a client that mixes up two ids gets a clear error instead of "not found".

## What it would cost today

- Every id in every response, request, path, cursor and event, and every stored link that holds an
  id (for example activity data and exports), would change shape. All clients would have to change
  at once, so it is a breaking change to `/api/v1`. CO-FND-13 itself says v1 changes are additive
  only.
- The prefix lives only at the edge (the database keeps `uuid`), so every route would need to add
  and strip it, and every test that compares ids would change. That is a large diff with no new
  feature for the person.
- No client mixes up ids today: the paths already say the type (`/jobs/{id}`, `/runs/{id}`), and
  the generated client types each id by its field.

## Decision

Do not add a prefix to v1. Keep plain UUIDv7 strings.

Revisit only when one of these happens:

1. A public API for other developers (not only our own web app and extension) is planned. Then
   add prefixes in `/api/v2` from the first day. Never mix the two shapes in one version.
2. Support or logs show real mix-ups between id types.

If either happens, the cheap path is this: prefix at the serializer edge only (a `TypedId`
pydantic type that writes `job_<uuid>` and accepts both shapes for one version), and keep `uuid`
columns as they are.

## What CO-FND-13 asks that is done or still open

- UUIDv7 ids: done.
- Additive-only v1, clients that accept unknown values, errors with a `code`, money as
  `{amount, currency, period}`: already the house rules (`docs/api-changelog.md`, the contract
  check in `make check`).
- `users.locale` and `users.currency`: added in migration 0178, with `GET`/`PATCH /api/v1/me`.
- `users.country` already exists (migration 0001), but no API shows it yet. `timezone` waits for
  the `feature/time-zone` branch, which adds it to the same `PATCH /api/v1/me`.
