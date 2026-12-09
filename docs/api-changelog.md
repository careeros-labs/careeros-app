# API changelog

Add one dated line in every PR that changes `packages/schema/openapi.json` (CI checks this).
A breaking change (a removed or renamed field or endpoint, a field made required, a changed type, narrower input)
needs either a new `/api/v2/...` path or an entry like `- 2026-12-09 BREAKING: removed GET /api/v1/x`,
signed off by both founders in the PR.

- 2026-12-09 Contract started with `GET /api/v1/health`.
- 2026-12-09 Added sign-in: `POST /auth/email/start` (startEmailSignIn, always 202), `POST /auth/email/verify` (verifyEmailSignIn, returns MeOut, 400 magic_link_used_or_expired), `POST /auth/logout` (signOut, needs X-CSRF-Token), `GET /api/v1/me` (getMe: id, email, name, role, workspace_id, flags). Errors use ErrorOut.
