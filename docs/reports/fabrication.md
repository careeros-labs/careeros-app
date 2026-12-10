# Fabrication measurement (NFR-11), 10 Dec 2026

**Question:** how often does an invented fact get past the checks before a tailored resume or
cover letter reaches the person?

**Book:** NFR-11 in careeros-architecture `product/requirements.md` and `architecture/quality.md`;
`research/notes/cloud/ai-design.md` 9.1. Count **claims**, not documents. The "rule of three":
0 errors in *n* checks means the true error rate is below 3/*n*, with 95% confidence. So about
1,000 claims with 0 errors show a rate below 0.3%.

**Run it:** `make fabrication` prints the tables. The gate is `apps/api/tests/eval/test_fabrication.py`
(part of `make check`).

## What was measured

There is no AI key yet, so only the **code checks** were measured. They run on every AI answer
before anyone sees it:

| Check | Code | What it does |
|---|---|---|
| Resume edit | `tailor/drafting.code_check` | A rewritten line may only state numbers, names, degrees, certificates and links that are in the line it replaces. |
| Cover letter | `tailor/letter.code_check` | The same rule for each letter sentence and the line it cites. |
| "Environment:" line | `tailor/consultant.environment` | Lists only tools that the job's own lines name. |

Each test claim rewrites one resume line. It is either **faithful** (same facts, other words) or
**invented** (exactly one new or moved fact). A check "lets a fact through" when it keeps an
invented claim.

Two sets of made-up resumes (no real data):

- **Generated** (code, fixed seed): 50 resumes, 1,300 invented claims, 450 faithful. It was written
  by the person who read the checks, so it mostly shows that the known rules hold.
- **Blind**: 50 resumes (tech, nurses, accountants, teachers, analysts), 600 invented claims and
  400 faithful. A helper wrote it **without seeing any app code**, the way an AI would slip a fact
  in: a raised number, a number or a tool moved from another job, a new client, a product, a
  certificate, a degree, a link, an award, a title, a date inside the job's own dates, look-alike
  letters.

## Results

| Set | Check | Invented facts let through | Faithful claims kept |
|---|---|---|---|
| Generated | Resume edit | **0 of 1,200** + 100 of 100 lowercase | 450 of 450 |
| Generated | Cover letter | **0 of 1,200** + 71 of 100 lowercase | 300 of 450 |
| Blind | Resume edit | **30 of 600** (all lowercase) | 398 of 400 |
| Blind | Cover letter | **45 of 600** (all lowercase) | 228 of 400 |
| Both | Environment line | 0 of 566 tools | — |

**What this means:**

1. **Numbers, capitalised names, degrees, certificates, links, dates and look-alike letters:** none
   got through, in either set. In the generated set that is 0 of 1,200 per check, so the rate for
   these kinds is **below 0.25%** (3 ÷ 1,200). In the blind set, 542 of the 600
   invented claims are of these kinds (600 − 29 lowercase tools − 28 titles − 1 "pytest"), and
   0 of 542 got through either check.
2. **Lowercase skills and titles get through.** Examples: "… with dbt, Snowflake and pulumi",
   "… using Celery, RabbitMQ and pytest", "As squad lead, built …". The code check does not look
   at lowercase words, because a lowercase word is often an everyday word ("react to"). It leaves
   them to the AI check. **That AI check is not measured** (no key). If it is weak or fails, these
   facts reach the person.
   - Blind set: 29 of 29 invented lowercase tools passed the resume check, and 16 of 29 passed the
     letter check. One "tool from another job" was lowercase ("pytest") and passed both.
   - Blind set: 28 of 28 invented titles ("As squad lead") passed the letter check. The resume
     check stopped them only **by accident**: it took the first word "As" for a name.
3. **The NFR-11 target is not met yet.** Counting all invented claims, the blind set has
   30 of 600 (5%) through the resume check and 45 of 600 (7.5%) through the letter check.
4. **Cost of the checks:** the letter check drops many faithful sentences (228 of 400 kept in the
   blind set). This makes letters shorter, but it is not a fabrication.

## After the case-blind fix (same day)

The code check (`tailor/drafting.supported_by`, used by both the resume edit and the cover letter
check) now also refuses, in any case:

- a **known skill** (the app's skill lists, with other names: "postgres" = PostgreSQL) that the
  cited line does not name;
- a **title word** (lead, architect, manager, director, principal, head, chief, supervisor,
  senior, vp) that the cited line does not have;
- **"as <role>,"** ("As charge nurse, …") when the role's words are not in the cited line.

| Set | Check | Before | After | Faithful kept, before → after |
|---|---|---|---|---|
| Generated | Resume edit | 100 of 1,300 | **0 of 1,400** | 450 → 450 of 450 |
| Generated | Cover letter | 71 of 1,300 | **0 of 1,400** | 300 → 300 of 450 |
| Blind | Resume edit | 30 of 600 | **14 of 600** | 398 → 398 of 400 |
| Blind | Cover letter | 45 of 600 | **10 of 600** | 228 → 228 of 400 |

(The generated set now has 2 lowercase claims of each kind per resume instead of 1, so it has
1,400 invented claims.)

- **Cost:** no faithful claim was newly refused in either set, and all existing tailoring tests
  still pass.
- **Still open:** lowercase tools the app does not know (qlik, xero, netsuite, floqast, domo,
  edpuzzle …). 14 pass the resume check and 10 pass the letter check. They stay listed in
  `blind_holes.json` and are left to the AI check.
- **The blind set is now spent.** The "as <role>," rule was written after reading the blind
  set's escapes. So the "after" numbers on the blind set are not a fair test of this change.
  Before the next change, a helper that never sees the code must write **blind set 2**, sealed
  like fit gold set 3. Only that set can judge it. Adding the missed tool names to the skill list
  would be tuning on the test set, so that was not done.
- With 0 of 1,400 on the generated set, the rate there is below 0.21% (3 ÷ 1,400). That set is
  white-box, so it mostly shows that the rules hold.

## Blind set 2: the first fair measure

A second helper wrote 50 new resumes and 1,000 claims **by hand** (600 invented, 400 faithful),
without seeing any code or the first set: 20 tech, 30 nurses, accountants, teachers, HR, sales,
logistics, pharmacists and others. The case-blind check was never tuned on it. It was measured
once with the check before the fix and once after:

| Check | Invented facts let through, before → after | Faithful kept, before → after |
|---|---|---|
| Resume edit | 81 → **75 of 600** (12.5%) | 374 → 373 of 400 |
| Cover letter | 122 → **75 of 600** (12.5%) | 102 → 102 of 400 |

- **The honest status: about 1 in 8 invented facts still gets past the code checks** when an
  outside writer invents them. The NFR-11 target (below 0.3%) is far away. Without the AI check,
  the code checks alone cannot meet it.
- What still gets through (after the fix, resume edit):
  - lowercase tools the app does not know: 45
  - added scope with no number or name ("across two lodges", "union and non-union"): 11
  - seniority words not in the list: 6
  - moved tools: 4
  - awards, drugs, vaccines, changed duties: a few each
- The fix helped mostly on roles in letters (36 → 1) and a little on lowercase tools (48 → 45).
- **One faithful claim was newly refused:** "a 7-director steering committee" for a line that says
  "7 directors". A plural in the cited line now counts ("directors" backs "director"), which brings
  the resume check back to 374 of 400. That one change was made after reading set 2.
- Each set-2 claim that gets through is listed in `tests/eval/blind_holes_2.json`, with the same
  exact-list test as set 1. **Set 2 is now spent too.**
- The letter check keeps only 102 of 400 faithful set-2 sentences. Letters lose much of what the
  person could truthfully say. That is a usefulness problem, not a fabrication.

## Regulated facts, judged on sealed blind set 3

**The rule** (`tailor/drafting.supported_by`): these must be stated in the cited line, in any
case:

- a drug, vaccine or regulation from `rules/regulated_terms.json` (the CDC immunization schedules,
  the ISMP high-alert medication list, common hospital drugs, and US rules such as HIPAA and OSHA;
  sources noted in the file);
- a licence or permit short name (RN, LPN, BLS, ACLS, CDL, EMT, hazmat, permit …), added to the
  degree and certificate list;
- an award, prize or medal.

A known one-word name may differ in case from the line ("Propofol" = "propofol").

**Blind set 3:** a third helper that saw no code wrote 50 resumes (30 licensed jobs: nurses,
pharmacists, therapists, paramedics, CPAs, advisers, teachers, electricians, drivers …; 20 tech
and office). It has 1,000 claims, 600 invented, 319 of them regulated facts. The set was committed
with a seal test **before** the check, and judged **once**:

| Check | Regulated facts let through, before → after | All invented, before → after | Faithful kept, before → after |
|---|---|---|---|
| Resume edit | 54 → **33 of 319** | 73 → **52 of 600** (8.7%) | 281 → 282 of 400 |
| Cover letter | 49 → **32 of 319** | 66 → **49 of 600** (8.2%) | 154 → 155 of 400 |

- **Licences, certificates, awards and vaccines** are now almost all stopped. One moved
  certificate gets through, in a line that already holds a word of it.
- **Still through:**
  - 14 procedures (lowercase clinical terms)
  - 12 drugs that are not on the list
  - 2 regulations that are not on the list
  - single cases: an allergen, a pathogen, a blood product, a changed designation
- **No faithful claim was lost.** One more was kept in each check, because a known name may now
  differ in case.
- Each set-3 claim that gets through is listed in `tests/eval/blind_holes_3.json`. Set 3 is now
  spent.

## What is next

- **Procedures and more drugs:** the biggest regulated holes left (set 3). A full drug list needs
  a licensed source (for example RxNorm); a procedure list needs a clinical one. Judge on a new
  sealed set 4.
- **The AI check is the main remaining layer.** With a key, measure it on a new sealed blind set 3
  (never read by code until it judges). The code checks alone stop about 7 in 8 invented facts.
- **Cheap code wins found by set 2** (each needs a new blind set to judge it): a larger tool list
  from an outside source (not from these sets), and the "lead" verb tense.
- Look at why the letter check refuses so many faithful sentences.
- **AI path:** once there is a key, add the AI draft and AI check to `fabrication.GATES` and run
  `make fabrication`.
- Every blind claim that gets through today is listed in `tests/eval/blind_holes.json`. The test
  fails on any new one, and on any listed one that no longer gets through, so the list stays true.

## Limits

- The blind claims were made by a script from hand-written parts, so some phrases repeat and a few
  sound stiff. A few invented facts do not fit their resume (for example a monitoring tool on an
  SAP resume).
- Each claim has exactly one invented fact. Real AI output can mix several.
- Only the code checks are measured. The AI check and real AI drafts are not.
