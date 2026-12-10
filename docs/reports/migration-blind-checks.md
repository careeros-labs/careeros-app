# Blind checks in migrations (audit, 10 Dec 2026)

## The problem in one paragraph

Migrations run as the database role `careeros_owner`. That role does **not** skip row-level security. Many tables have **FORCE ROW LEVEL SECURITY**, and during a migration no person is set. So on those tables the migration role **sees no rows**. A check that reads rows then finds nothing and passes, even when bad rows exist. We call that a **blind check**.

## What is blind and what is not (proved)

Proved on Postgres 18.7 in a throwaway database with made-up rows, and again by the test `apps/api/tests/platform/test_blind_migration_checks.py`.

| Kind of check in a migration | Blind on a FORCEd table? | Why |
|---|---|---|
| A `DO` block that counts rows and raises an error (`count(*)`, `IF EXISTS … RAISE`) | **Yes** | It is a normal query, so row security hides every row. |
| A data fix (`UPDATE`, `DELETE`, `INSERT … SELECT`) | **Yes** | It touches the rows it can see: none. The fix silently does nothing. |
| `VALIDATE CONSTRAINT` of a **foreign key**, or `ADD CONSTRAINT … FOREIGN KEY` without `NOT VALID` | **Yes**, when the **child** table (the one that holds the link) is FORCEd | Postgres checks old rows with a query that row security limits. FORCE on the parent table alone does not matter. |
| `VALIDATE CONSTRAINT` of a **CHECK** constraint | **No** | Postgres reads the table itself for it. |
| Foreign keys and CHECKs on **new** rows (normal app writes) | **No** | Those are checked row by row, without row security. |

Example: a table holds 1 bad row. The migration's `count(*)` returns **0**, a foreign-key `VALIDATE` says **valid**, and a CHECK `VALIDATE` correctly **fails**.

## Every case on `main` (all 79 migrations, up to 0148, were scanned)

| Migration | What it meant to check | Child table FORCEd since | Blind? | Could a bad row have slipped through? |
|---|---|---|---|---|
| 0018 | `jobs_requisition_fkey`: a job's `requisition_id` points at a real requisition | 0004 | **Yes** | **No.** 0016 added the column empty and the key at the same time, so every later value was checked on insert. Nothing old could break it. |
| 0018 | `jobs_private_never_grouped` (CHECK) | 0004 | No | No: CHECK constraints are not blind. |
| 0019 | `interview_rounds_application_workspace_fkey`: a round sits in the same workspace as its application | 0017 | **Yes** | **Was possible, now closed:** rounds saved between 0017 and 0018 were never checked (the test seeds one and shows 0019 marked the key valid). 0163 (#272) then validated `interview_rounds_application_person_fkey` on (application, workspace, person) **with FORCE off**, so any such round would have stopped it; it ran clean on the owner's live database on 10 Dec. |
| 0021, 0111, 0137, 0142 | CHECK constraints | — | No | No. |
| 0042 | `mail_messages_application_workspace_fkey` | 0040 | **Yes** | **No.** The column was new and all empty when it was validated. |
| 0119 | `jobs_captured_by_fkey` and the backfill of `captured_by` | 0004 | No | No: 0119 switches FORCE off for that transaction, as it should. |
| 0014, 0015, 0132 | `RAISE` inside functions | — | Not migration checks | These run later, when the app calls them, as roles that can see their rows. |

**Data fixes:** no migration on `main` changes or reads existing rows of a FORCEd table at migration time, except 0119, which switches FORCE off first. **No past data fix was skipped.**

**Not on `main` yet:** 0163 (person keys) had both a blind `DO` check and blind foreign-key `VALIDATE`s; it was fixed before landing by switching FORCE off for its transaction (review 81). 0146 (review queue) only validates CHECK constraints on new columns, so it is not blind.

## What the owner can do on his real database

`tools/revalidate_constraints.sql` is **read-only**. It runs in a `BEGIN READ ONLY` transaction and ends with `ROLLBACK`, so any write would fail and nothing changes. It prints **counts only**, never row contents:

1. one line per foreign key: `child_table`, `constraint_name`, `broken_rows` (rows whose link columns are all filled but point at no parent row);
2. the constraints still marked `NOT VALID`.

Run it as a superuser, so row security hides nothing:

```sh
psql -X -v ON_ERROR_STOP=1 -d careeros -f tools/revalidate_constraints.sql
```

Every `broken_rows` should be **0**. The one known exposure (0019) is already closed on the owner's database by 0163, so running the script is optional: a full re-check of all the other links. It refuses to start unless it runs as a superuser or a BYPASSRLS role, and it limits each run to 10 minutes; run it off-peak. If a count is above 0, fix those rows before trusting the key. This audit did **not** run the script on any real database.

Two constraints are left `NOT VALID` **on purpose** and show in part 2: `resumes_plain_or_sealed` and `profile_facts_sealed_value_is_null` (0011). Rows from before encryption stay plain until `worker_main encrypt-existing` seals them; a migration cannot, because SQL has no key.

## Rule for new migrations

Before a migration checks, validates a foreign key on, or changes rows of a FORCEd table, switch FORCE off for that table **inside the same transaction**, and switch it back on before the end (as 0119 and 0163 do). A CHECK `VALIDATE` does not need this.
