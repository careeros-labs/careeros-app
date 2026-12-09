# Code adapted from Job Hunter

Job Hunter: https://github.com/achyuth-pothuganti/job-hunter, by Achyuth Pothuganti (co-founder).
It has no LICENSE file. The owner stated on 7 Dec 2026, 12:37: "there is no issues with that" (reuse allowed);
recorded in the old CareerOS repo, docs/decisions/log.md. Still to do: ask Achyuth to add an MIT LICENSE.

Rules: copy only the pieces listed here; put `# Adapted from Job Hunter <file>` above each piece; adapt it to
this repo's rules (async, `%s` parameters, no secrets, pure parsers for untrusted text, tests first).
The full allow-list and the never-copy list are in the old CareerOS repo, `docs/third-party/job-hunter.md`
(commit cdeed7b of Job Hunter). Never copy: JobSpy `search.py`, Dice search, Remotive, the SmartRecruiters API
code, the Chrome user agent, the Easy Apply watcher, app passwords in JSON, discovery auto-watch.

## Taken into this repo

| Job Hunter file | What | Here |
|---|---|---|
| `sources.py` (Ashby part) | `includeCompensation=true`, skip unlisted jobs | `apps/api/src/careeros_api/sources/readers/ashby.py` |
| `sources.py` (Workable part, through old CareerOS `adapters.py`, T115, taken 9 Dec) | the widget API address with `details=true` | `apps/api/src/careeros_api/sources/readers/workable.py` |
| `signals.py` (through old CareerOS `posting_signals.py`, taken 8 Dec) | staffing and consulting firm name lists, staffing and "our client" wording | `apps/api/rules/org_signals.json`, `apps/api/src/careeros_api/jobs/poster.py` |
| `resume.py` (`SYNONYMS`, `IMPLIED_BY`, `contains_term`; through old CareerOS `rules/skill_synonyms.json`, T107, taken 9 Dec) | skill synonyms (both ways), one-way implied skills, whole-word skill matching | `apps/api/rules/skill_synonyms.json`, `apps/api/src/careeros_api/matching/skills.py` |
