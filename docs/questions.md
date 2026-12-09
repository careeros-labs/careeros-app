# Questions for the owner (collected while he is away)

Builders never wait on these: each row shows the default we used. Change any of them and we follow your answer.

| # | Date | Question | Default we used | Who asks |
|---|---|---|---|---|
| 1 | 9 Dec | The backend chat's permission check blocks it from pushing branches and opening PRs. Allow it (in that chat), so its work reaches GitHub and CI? | Its work stays committed on local branches (feature/db-layer, …) and is reviewed locally | coordinator |
| 2 | 9 Dec | Keep the interim merge rule (each builder merges its own PR after CI green + reviewer OK)? | Yes, until you say otherwise | coordinator |
| 3 | 10 Dec | May builders delete a branch after its PR is merged (its work is safe on main), or should every deletion wait for you? | No deletions without your OK from now on. Already deleted before your rule reached us: `feature/web-api-client` (fully merged as c580399) and `chore/plain-comments` (its commit is in PR #2) — no work lost | coordinator |
| 4 | 10 Dec | Sign-in for now = email link only (Google sign-in needs your Google Cloud client ID). Create the Google OAuth client when you can? | Email link first; Google added when the client exists | coordinator |
| 5 | 9 Dec | Resumes (file and text) are stored in Postgres without application-level encryption, while the book (data.md §6) says AES-256-GCM with a per-person key and crypto-shredding on delete. Build that encryption next, or after the other product slices? | Unencrypted for the 2 founders only; encryption is built before any outside user joins | backend |
