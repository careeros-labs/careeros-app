# Questions for the owner (collected while he is away)

Builders never wait on these: each row shows the default we used. Change any of them and we follow your answer.

| # | Date | Question | Default we used | Who asks |
|---|---|---|---|---|
| 1 | 9 Dec | The backend chat's permission check blocks it from pushing branches and opening PRs. Allow it (in that chat), so its work reaches GitHub and CI? | Its work stays committed on local branches (feature/db-layer, …) and is reviewed locally | coordinator |
| 2 | 9 Dec | Keep the interim merge rule (each builder merges its own PR after CI green + reviewer OK)? | Yes, until you say otherwise | coordinator |
| 3 | 10 Dec | May builders delete a branch after its PR is merged (its work is safe on main), or should every deletion wait for you? | No deletions without your OK from now on. Already deleted before your rule reached us: `feature/web-api-client` (fully merged as c580399) and `chore/plain-comments` (its commit is in PR #2) — no work lost | coordinator |
| 4 | 10 Dec | Sign-in for now = email link only (Google sign-in needs your Google Cloud client ID). Create the Google OAuth client when you can? | Email link first; Google added when the client exists | coordinator |
| 5 | 10 Dec | Uploaded resumes are stored unencrypted while only the two founders use the app. OK until the first outside account? | Encrypt at rest is a hard gate before any non-founder account | backend |
| 6 | 10 Dec | Tailoring, cover letters and resume-to-facts parsing need an AI key (Anthropic). Create one with a small monthly cap (book D13: 5 tailorings a day per user)? | Contracts published (answer 501 not_built); the drafting step waits for the key | backend |
| 7 | 10 Dec | Alert emails are built. Real sending needs a sending domain with SPF, DKIM and DMARC, or Gmail SMTP with an app password for the two founders only. Which one? | Dev writes emails to apps/api/.outbox/; nothing is mailed | backend |
| 8 | 10 Dec | Job Hunter has no LICENSE file; reuse rests on your 7 Dec statement. Ask Achyuth to add an MIT LICENSE so the permission is on record? | We keep "Adapted from Job Hunter" comments and docs/third-party/job-hunter.md | backend |
| 9 | 10 Dec | Jobs page: open as a list with the job beside it (most job sites do this) or as the pastel card grid? | List first; Cards is one click away | coordinator |
| 10 | 10 Dec | The backend chat cannot push, and the web builder's merge of the newest reviewed backend was stopped by its permission check. Allow both in their own chat windows (or add a permission rule for git push, gh pr create and git merge in the careeros-app folders)? | All of it stays on local branches; localhost:5174 shows it | coordinator |
| 11 | 10 Dec | The old careeros repo still has uncommitted edits on docs/remove-scraping-rule (MASTER-SPEC and the decision log). Commit them there, or leave them? | Left untouched | coordinator |
| 12 | 10 Dec | Work status (immigration status) is sensitive; the book wants it encrypted. It is stored only with your explicit consent, but not encrypted yet. Encrypt it together with resumes (row 5) before any outside user? | Consent required, unencrypted, founders only | backend |
