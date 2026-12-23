# Patterns from this codebase (commit 1ce6700)

## Amount validation
Incorrect, `_validate_amount`: `amount < min` and `amount > max` are both False for NaN, so `nan` is stored and the balance becomes `nan`.
Correct: reject unless `math.isfinite(amount)`. Validate, convert and pass on the converted value: today a string `"50"` is validated, stored, and then the success message formatting raises, so a saved row is reported as failed and users add it twice.
Prefer integer paise for new money code. Binary floats accumulate error.

## Ignored results
Incorrect, `FinancesTab.add_transaction` and `TasksTab.add_task`: the result is dropped, the field cleared and "added" spoken, even when nothing was saved.
Correct, `HabitsTab.log_habit`: `if result.get('success'): ... else: QMessageBox.information(...)`.

## Encrypted columns
Incorrect, `HabitManager.analyze_patterns`: `WHERE transaction_type = 'expense'` matches no rows. `search_transactions` has the same filter and also returns 0.0 for amounts, because `_decrypt_transaction` never decrypts `amount`.
Correct: `db.get_all_transactions()` then filter in Python.

## FTS5 external content
Incorrect: `DELETE FROM tasks_fts WHERE rowid = old.id` in the trigger. After a title change the old word still matches and integrity-check fails with "database disk image is malformed".
Correct:
```sql
INSERT INTO tasks_fts(tasks_fts, rowid, title, description)
VALUES('delete', old.id, old.title, old.description);
```
followed for updates by a normal insert of the new values. Existing databases need `DROP TRIGGER` first (they use IF NOT EXISTS) and one `INSERT INTO tasks_fts(tasks_fts) VALUES('rebuild')`.
Quote user text for MATCH: `c++`, `foo-bar` and `"open` currently raise.

## Reminder times
Three formats are written: `YYYY-MM-DD HH:MM` (GUI, voice), `YYYY-MM-DD HH:MM:SS` (assistant) and whatever an LLM returns. `check_reminders` compares text with minute precision, so the second fires up to a minute late and `18:00:00` fires at once.
Correct: one parse and format function in one reminder owner.

## Same-day habit logs
`_has_logged_today` checks in Python only. The table accepts duplicates, and completion then exceeds 100 percent. Correct: `UNIQUE(habit_id, date)` after removing duplicates.

## Shadowed import
`process_command` contains `from datetime import datetime` in one branch, which makes `datetime` local to the whole function. A reminder without a date then fails with UnboundLocalError.
