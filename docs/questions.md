# Questions for the owner (collected while he is away)

Builders never wait on these: each row shows the default we used. Change any of them and we follow your answer.

| # | Date | Question | Default we used | Who asks |
|---|---|---|---|---|
| 1 | 9 Dec | The backend chat's permission check blocks it from pushing branches and opening PRs. Allow it (in that chat), so its work reaches GitHub and CI? | Its work stays committed on local branches (feature/db-layer, …) and is reviewed locally | coordinator |
| 2 | 9 Dec | Keep the interim merge rule (each builder merges its own PR after CI green + reviewer OK)? | Yes, until you say otherwise | coordinator |
| 3 | 10 Dec | May builders delete a branch after its PR is merged (its work is safe on main), or should every deletion wait for you? | No deletions without your OK from now on. Already deleted before your rule reached us: `feature/web-api-client` (fully merged as c580399) and `chore/plain-comments` (its commit is in PR #2) — no work lost | coordinator |
| 4 | 10 Dec | Sign-in for now = email link only (Google sign-in needs your Google Cloud client ID). Create the Google OAuth client when you can? | Email link first; Google added when the client exists | coordinator |
| 5 | 9 Dec | Resumes (file and text) are stored in Postgres without application-level encryption, while the book (data.md §6) says AES-256-GCM with a per-person key and crypto-shredding on delete. Build that encryption next, or after the other product slices? | Done: resumes (file and text) encrypted at rest (AES-256-GCM, a key per person, shred step). Still open: the key store lives in the main database, so deleting a key does not reach backups | backend |
| 12 | 10 Dec | Work status (immigration status) is sensitive data; the book wants it encrypted. | Done: work status encrypted at rest (AES-256-GCM, a key per person; consent withdrawal deletes its history). Still open: the key store lives in the main database, so deleting a key does not reach backups. | backend |
| 13 | 9 Dec | The book (CO-TRK-01, 3rd pass) says an application "closes automatically as Ghosted after N quiet days, with one-tap undo". The follow-ups slice was asked to only **suggest** it. Keep suggest-only, or move it automatically with undo? | Suggest only: `GET /follow-ups` shows `maybe_ghosted` after 21 quiet days; the stage changes only when you click | backend |
| 14 | 9 Dec | The book (CO-TRK-04) counts follow-up waits in **working days**; the old app and this slice count **calendar days** (7 by default, you can change it). Switch to working days? | Calendar days, in UTC | backend |
