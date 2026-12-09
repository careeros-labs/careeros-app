# Spec: web sign-in with an email link        Lead: Phanindra   Flag: none (sign-in is the door)   Order: 1 of 3
Requirements: CO-ADM-01 (email link, sign out), CO-API-05 (same site, link page POSTs, CSRF), NFR-10 (WCAG 2.2 AA, 3.3.8), H7, H8

## User story
As a founder, I type my email, click the link in the email, and land on Today, signed in. I can sign out from
the user menu. Any app page sends me to sign-in when I am not signed in.

## API (real contract from the backend chat; `make gen` makes the hooks, never hand-written fetch)
POST /auth/email/start  {email}   -> 202 always (never says if the address has an account)
POST /auth/email/verify {token}   -> 200 MeOut {id, email, name, role, workspace_id, flags}
                                     + cookies __Host-session (HttpOnly) and __Host-csrf (readable)
POST /auth/logout (signOut)       -> 204 (needs X-CSRF-Token; packages/api-client/src/fetcher.ts already adds it)
GET  /api/v1/me                   -> 200 MeOut, or 401 {error: {code: "unauthenticated"}}
Errors we handle by code: 422 validation_failed, 400 magic_link_used_or_expired, 401.
At the per-address limit, start still answers 202 (it never says why), so the form has no "too many tries" state.
Dev: the Vite proxy forwards /api **and /auth** to :8000 (today it forwards only /api: add /auth).

## Screens and states
1. S01 `/sign-in` — one labelled email field (type=email, autocomplete=email, paste allowed, no CAPTCHA),
   button "Email me a sign-in link".
   - sending: button disabled, text "Sending…"
   - sent: "Check your email. We sent a link to ravi@example.com. It works once, for 15 minutes."
     + "Use a different email" (back to the form). Focus moves to this heading.
   - field error (empty, bad format, 422): text under the field, linked by aria-describedby; focus on the field.
   - network / 500: "We could not reach CareerOS. Try again."
   - already signed in (/me is 200): go to Today.
2. Link page `/sign-in/link#token=…` (public route; /auth/* belongs to the backend proxy, so the page is not there)
   - First remove the hash from the address bar (`history.replaceState`), then POST the token **once**.
     Never send the token in a GET or a query string, never log it.
   - Do the POST in the route's `clientLoader`, not in a `useEffect` (React StrictMode runs effects twice; the
     second POST would fail as "used").
   - verifying: "Signing you in…" (role=status) · success: go to Today (`/`), replace history.
   - used or expired (400) and missing token: "This link has expired or was already used. A link works once,
     for 15 minutes." + button "Send a new link" (→ /sign-in).
   - network / 500: "We could not reach CareerOS. Open the link from your email again."
3. Signed-in guard — one layout route wraps every app page (Today now; Jobs and Applications later). It calls
   `useGetMe`. pending: nothing for 300 ms, then a page skeleton · 401: `<Navigate to="/sign-in" replace />`
   · other error: "We could not check your sign-in." + Try again. Any 401 from any query or mutation (root
   QueryCache / MutationCache `onError`) clears the whole query cache, so the guard asks /me again and redirects.
4. User menu — at the bottom of the sidebar (owner, 10 Dec: "keep the side bar"): a real `<button>` with the user's name (email if no name), aria-expanded;
   opens a small panel (the native `popover` attribute is enough: Esc and outside click close it, focus returns).
   Item "Sign out": "Signing out…" (never optimistic) → on 204 or 401: clear the query cache, go to `/sign-in`
   with "You are signed out." · other error: "Could not sign out. Try again." and stay.

## Acceptance checks (test names; Vitest + MSW in features/auth, one Playwright flow)
sign-in-form.test.tsx: shows "Check your email" after start answers 202
sign-in-form.test.tsx: shows the field error next to the email field on 422 and moves focus to it
sign-in-link.test.tsx: removes the token from the address bar before it POSTs, and POSTs it once
sign-in-link.test.tsx: shows "expired or already used" on magic_link_used_or_expired and links to /sign-in
app-layout.test.tsx: sends any app route to /sign-in when /me answers 401
user-menu.test.tsx: Sign out calls signOut, clears the cache and shows /sign-in
e2e/sign-in.spec.ts: Ravi opens /jobs, is sent to sign-in, uses the link, lands on Today, signs out (axe: no
  serious or critical issue; network faked with page.route, fictional data only)

## Files the builder may touch
apps/web/app/routes.ts · apps/web/app/root.tsx (401 → clear cache) · apps/web/app/routes/sign-in.tsx,
sign-in-link.tsx, app-layout.tsx (new) · apps/web/app/features/auth/** (new) · apps/web/vite.config.ts (/auth proxy)
· apps/web/package.json, pnpm-lock.yaml, vitest + playwright config, apps/web/e2e/** · Makefile `check-web`
(add `pnpm --dir apps/web test`) · packages/api-client/src/generated **only through `make gen`**.
New dev packages (msw, @testing-library/react, jsdom, @playwright/test, @axe-core/playwright) need a "why"
line in docs/decisions/log.md first: the coordinator writes it, not the builder.

## Not in this slice
Google sign-in (waits for the owner's Google client ID) · passkeys and 2FA · sessions list and "sign out
everywhere" · sign-up questions (18+, terms tick) · email change and recovery · "come back to the page you were
on" after sign-in, and saved drafts on 401 · the login-CSRF browser binding (nonce cookie) · other tabs signing out.

## Numbers we will watch
Sign-in link → signed in success rate; share of 400 used-or-expired (mail scanners eating links shows here).

## Contract changes asked of the backend chat (status 10 Dec)
1. Put the /auth routes in openapi.json with operation_ids (`startEmailSignIn`, `verifyEmailSignIn`, `signOut`,
   `getMe`) and the MeOut schema, so `make gen` makes the hooks. Done on identity.
2. Confirm verify's error: `400 magic_link_used_or_expired` (API §7) for used, expired and unknown tokens. Done.
3. Start's limit answer: answered, it is 202 like every other start (no 429).
4. The email link must be `<origin>/sign-in/link#token=…` (the book said `/auth/magic`; /auth is the backend's path). Done.
5. Later, for the Jobs and Tracker flags: add `flags: {name: bool}` to MeOut (missing flag = off). Done.
6. Question: the book's login-CSRF guard (`__Host-login-nonce` cookie, confirm screen in another browser) — now or later?
