# Keep the person keys out of database backups (CO-PRIV-04)

Status: accepted with 6 changes (review by 81, 10 Dec 2026), below.

## The problem

CO-PRIV-04 (careeros-architecture `product/requirements.md`): one data key per person; deleting the
account destroys the key, "so even backup copies become unreadable".

Today each person's data key sits, wrapped by the master key, in the `user_keys` table of the main
database (`platform/crypto.py`, migration 0011). `infra/backup.sh` dumps the whole database every
night and keeps 7 daily and 4 weekly files. So:

- A backup made before a deletion still holds the person's wrapped key, and the same master key
  opens it. Shredding the key in the live database does not reach the backups. The book's
  architecture/security.md ("Crypto-shredding" row) names this gap.
- Weekly backups live 4 weeks, so a deleted person's data stays readable from backups for up to
  about 4 weeks.

## What the book allows

architecture/security.md, "Crypto-shredding": "wrapped user keys stored outside DB backups OR master
key rotated and old versions destroyed after the backup window; backup retention 30 days. Default
(a): `user_keys` in a separate small key store, not in DB backups, with its own 7-day backup window.
After any restore, replay the deletion list before opening the DB to traffic."

## Proposal: option (a), done in the backup, not with a second database

Keep the `user_keys` table where it is: the same database, the same row-level security, and the same
transaction as the data it opens. Change only what the backups hold:

1. **Main backup without keys.** `backup.sh` dumps with `pg_dump --exclude-table-data=user_keys`.
   The table's shape is in the dump, but none of its rows. The main file keeps its 7 daily and 4
   weekly copies. It holds only ciphertext that no key in it can open.
2. **A small key backup, 7 days only.** A second file, `careeros-keys-<date>.dump.age`, holds only
   the `user_keys` rows (`pg_dump --data-only -t user_keys`). It is encrypted with the same age key,
   in `daily-keys/`, keeps the newest 7, and has **no weekly copy**.
3. **A deletion list that survives restores.** A new table `key_shreds (user_id, shredded_at)` in the
   main database, append-only, which `crypto.shred` writes in the same transaction. It is in the main
   backup. It holds no personal data: an id and a time.
4. **Restore = main file, then newest key file, then replay.** A new short script,
   `infra/restore-keys.sh`, runs `UPDATE user_keys SET dek_wrapped = NULL ... WHERE user_id IN
   (SELECT user_id FROM key_shreds)` before the app starts. docs/deploy.md "Back up and restore" gets
   this step.

**What a person gets:**

- After a deletion, the live key is gone at once.
- Every key backup made later has no key for them.
- The last key backup that still had it is pruned within 7 days.
- Main backups never held it.

So: "unreadable in every backup within 7 days". That is inside the book's 30 days and the same as
the book's default (a).

## Changes from the design review (81, 10 Dec)

1. **The migration copy must see the rows.** `user_keys` has FORCE row-level security, so the owner
   role sees 0 rows. The migration runs NO FORCE, then copies the old tombstones
   (`destroyed_at IS NOT NULL`) into `key_shreds`, then FORCE again, in one transaction (the 0119
   pattern). Test: a tombstone made before the migration lands in `key_shreds`.
2. **`key_shreds.user_id` has no FK.** Account erase deletes the `users` row and `user_keys`
   cascades from it. A cascading FK would delete the shred record exactly when it matters. Test:
   after an erase, the `key_shreds` row is still there.
3. **The replay keeps the CHECK.** `user_keys` requires `(dek_wrapped IS NULL) = (destroyed_at IS NOT
   NULL)`, so the replay sets both: `dek_wrapped = NULL, destroyed_at = s.shredded_at`, for rows
   that still have a key.
4. **The replay must not be blind.** `infra/restore-keys.sh` takes the database URL as a required
   argument (no default: the default URL is the live database). It runs the replay as a role that
   row-level security does not hide rows from, prints how many keys it destroyed, and fails when
   any shredded id still has a key afterwards. The round-trip test asserts that count.
5. **Keys are dumped after the main file.** A person shredded in between has a NULL key in the keys
   file, so that is fine. A person who signs up in between has a key but no data in the main file,
   which is harmless. Data sealed in the main file always had its key first, so that key is in the
   later keys file. Test: the order of the two dump calls.
6. **The keys file is now needed for every restore.** Without a keys file of 7 days or less, every
   main backup (the weekly ones too) opens nothing. So:
   - `daily-keys/` gets the same off-site copy as `daily/`;
   - `backup.sh` fails loudly when the keys dump fails;
   - deploy.md says "restore = any main file + the NEWEST keys file";
   - keep an old master key until the last keys file made with it is older than 7 days.

## Changes from the code review (81, 10 Dec)

- **A keys file newer than the main file broke every restore.** `user_keys.user_id` references
  `users`, so the key of a person who signed up after the main file made the whole keys COPY
  fail, and then nobody's data opened. The keys file is now restored with `--disable-triggers`
  (superuser only). `restore-keys.sh` first removes keys that have no person, and prints how many.
  Test: a person made between the two dumps → the restore works, the older person opens, and the
  orphan key is removed.
- **Known gap (follow-up):** an account erased after the main file was made comes back with the
  restore: its `users` row, its plain columns, and no `key_shreds` row. Its sealed data stays
  unreadable, because the newer keys file holds no key for it. But the book wants the deletion
  list replayed before traffic. A follow-up could put the deletion list in the keys file (always
  the newest) and run the account erase for those ids. Until then, deploy.md says to erase it
  again by hand.

## Why not the other ways

- **A second database for keys:** the key and the data could no longer change in one transaction.
  Key creation, shredding and account erase would need two databases to agree, which is more code
  and more ways to leave a person half-deleted. It also needs a new role setup. The backup split
  gives the same guarantee.
- **Rotate the master key and destroy old versions:** this needs a key service or manual key
  destruction on a schedule. It also makes every old backup unreadable for everyone, and it cannot
  be tested here.

## Tests (written first)

1. **Backup script (existing fake-docker test, extended):**
   - the main dump call has `--exclude-table-data=user_keys`
   - a second keys file is written to `daily-keys/`
   - only 7 key files are kept, with no weekly copy
   - the script stops if either dump fails
2. **Real Postgres round trip (new):**
   - make a fictional person with sealed data, shred the key, then run the same `pg_dump` arguments
     as `backup.sh` against the test database
   - restore both files into a fresh scratch database, then run the replay
   - assert that the person's sealed value does not open: no key row in the main file;
     `KeyDestroyedError` after the key file and the replay
   - a second person who was not shredded still opens, so the test proves the backups work
   - a key file made before the shred, plus the replay, also does not open
3. **`crypto.shred` writes `key_shreds` in the same transaction** (unit test). The table is
   append-only for the app role (a guard like the other append-only tables).

## Open points for the reviewer

- **CI:** the round-trip test needs `pg_dump` and `pg_restore` version 18. The CI runner has
  Postgres 18 only as a service container. Proposal: install `postgresql-client-18` from the
  official PGDG apt repo in ci.yml (with a reason line in docs/decisions/log.md). Locally Homebrew
  postgresql@18 has them. The test fails, never skips, when the tools are missing.
- **Migration:** one forward-only migration adds `key_shreds` (empty, no data moved or dropped).
  Existing tombstones (`user_keys.destroyed_at`) are copied into it in the same migration.
- **Already-written backups** on any server still hold keys, and keep them until they age out (up to
  4 weeks). There is no cloud server yet, so this affects only local test backups. The note in
  deploy.md says so.
- **Not covered:**
  - files in object storage (not built yet);
  - Gmail tokens: they are sealed with the server secret, not the person's key, so backups keep them
    openable. This is acceptable only because a deletion revokes them at Google.
