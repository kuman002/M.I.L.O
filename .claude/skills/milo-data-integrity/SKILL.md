---
name: milo-data-integrity
description: Reviews M.I.L.O.'s SQLite layer and the task, finance, habit and reminder rules - schema, migrations, transactions, FTS5, encrypted columns, caches, money, dates and streaks. Use for changes to database.py, any manager, GUI code that runs SQL, a new table or column, or symptoms such as a wrong balance, NaN or zero amounts, off-by-one-day dates, missing or repeated reminders, broken search or lost records.
---

# M.I.L.O. data integrity

## Scope
Whether stored data is correct, complete and recoverable. Text parsing belongs to `milo-command-safety`, key storage to `milo-privacy-security`, dialog re-entrancy to `milo-qt-runtime`.

## Verified context
- `Database.conn` is a property: each thread gets its own `sqlite3` connection. Save with `with db.conn as conn:`, which commits or undoes everything. A bare `execute` for a write leaves a transaction open and blocks other threads.
- `migrate_schema` runs at each start, stores `SCHEMA_VERSION` in `user_version` (2 since phase A4, and it stays lower until the finance clean-up has succeeded), and rewrites every finance row through `_encrypt_existing_finances`.
- Finance `transaction_type`, `category`, `amount` and `description` are Fernet ciphertext. SQL filters, sums and indexes on them cannot work; only `date` is queryable.
- `reminders` is not in `create_tables`. It is created in `src/assistant.py` and `src/gui/reminders_tab.py`.
- Managers cache for 300 s and must be invalidated after each write. `_invalidate_cache` replaces the dict so that a read running in another thread cannot store an old value. GUI tabs sometimes write through `db` directly.
- The database path `data/milo.db` is relative to the working directory; the key path is relative to the source tree.

## Procedure
1. For each write, name the owner: manager method, or raw SQL elsewhere (a finding, because validation and cache invalidation are skipped).
2. Follow the result dict to the user. Managers report failure through `success: False` and do not raise.
3. Check each write, and every multi-statement write as a whole, is inside one `with db.conn as conn:`.
4. For finance queries, confirm filtering happens after decryption. For money, confirm finite, positive and exact handling.
5. For dates, label each value UTC or local. `CURRENT_TIMESTAMP` and `date('now')` are UTC; Python `datetime.now()` is local. Text comparison needs one format.
6. For schema changes, raise `SCHEMA_VERSION` and require a backup with `scripts/backup.py`, a forward step and a tested restore. Test on a synthetic database that has old rows.
7. Compare with [references/patterns.md](references/patterns.md).

## Security and performance
- Failed decryption must be visible. Today it reads as 0.0.
- Each balance or summary decrypts all rows. Count full scans per refresh before adding another.

## Severity
- Critical: normal use destroys or irrecoverably loses records.
- High: wrong amounts, wrong target, silent write failure reported as success, or silent data corruption.
- Medium: wrong totals at boundaries, stale cache, duplicate rows.
- Low: unused indexes and tables.

## Verification
Use `Database(db_path=<temp file>)` and synthetic rows. `Database()` also creates `assets/.vault_key`, so run from a copy of the source, never against a real `data/` folder. For FTS run `INSERT INTO tasks_fts(tasks_fts, rank) VALUES('integrity-check', 1)`.

## Plugins
- `ecc:python-reviewer` agent for general correctness; `ecc:database-migrations` for rollout. `ecc:database-reviewer` is PostgreSQL-specific, so do not apply its advice to SQLite unchecked.
- `variant-analysis:variant-analysis` for ignored result dicts and direct `db` writes.

## Output
Per finding: ID, severity, confidence, `file:line`, trigger -> stored value -> expected value, existing data affected (yes / no / unknown), fix, repair step, test.

## Done when
Each changed write has an owner, a failure path the user can see, a transaction boundary and a cache decision, and each changed date has a time zone label.
