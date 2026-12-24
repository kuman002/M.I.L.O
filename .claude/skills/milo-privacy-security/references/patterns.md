# Patterns from this codebase (commit 1ce6700)

## Plaintext copy beside ciphertext
Incorrect, `FinanceManager.add_expense` before phase A4: encrypts the row, then `log_activity('expense_added', f"{category}: {amount}")` stores the same values in plaintext.
Correct: log the event type and row id only. `Database._remove_readable_finance_copies` cleans old rows once: blank them, VACUUM, then truncate the WAL. Blanking alone leaves the text in unused pages.

## Work before unlock
Incorrect, `MainWindow.__init__` before phase A4: `refresh_timer.start(30000)` runs before `_ensure_pin()`. The PIN dialog keeps the event loop alive, so due reminders are shown and spoken while locked.
Correct: authenticate first, then open the database, build tabs and start timers.

## PIN reset by deletion
Incorrect: `has_pin()` only checks that two files exist. Deleting one offers "Create a new PIN" with all data readable.
Correct: if a database exists without PIN files, refuse and require recovery. Real protection needs the vault key wrapped by a PIN-derived key or by Windows DPAPI.

## Silent key loss
Incorrect: a missing key file is replaced by a new key, `decrypt_text` returns ciphertext and `_decrypt_amount` returns 0.0. The balance shows 0.00.
Correct: verify a stored known value at startup and stop with a recovery message. Never create a key when encrypted rows exist.

## Good patterns to keep
`hmac.compare_digest`, a random salt per PIN, 200,000 PBKDF2 rounds, the `gmail.readonly` scope, parameterized SQL, and the field allowlist in `Database.update_task`.
