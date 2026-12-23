# Patterns from this codebase (commit 1ce6700)

## Timer and modal dialog
Incorrect, `check_reminders`: reads pending rows, opens `QMessageBox.information`, speaks with `wait=True`, and only then marks the row completed. The timer fires inside the dialog's event loop and shows the same row again.
Correct: update the status before showing the dialog, or return early while one is open.

## Long work
Incorrect: `handle_voice_command` runs `self.assistant.process_command(text)` directly for ADD_TASK and ADD_EXPENSE. With an LLM call that has no timeout, the window hangs.
Correct: `self._run_assistant_command_async(text, source="voice")`.

## Microphone status
Incorrect: `QTimer.singleShot(3000, lambda: self.update_status("... Listening..."))` runs even after the user stopped listening, and `_listen_loop` can stop itself without telling the GUI.
Correct: check `self.is_listening` in the callback, and emit a stopped signal from the loop.

## AM/PM question
Incorrect: a pending clarification consumes every later command, and "I am busy" counts as AM.
Correct: accept only a short direct answer, allow cancel, and expire the question.

## Contrast, computed from the hex values
| Element | Ratio | Needed |
|---|---|---|
| Light KPI tasks #38BDF8 on #DBEAFE | 1.76 | 3.0 |
| Light KPI balance #34D399 on #DCFCE7 | 1.75 | 3.0 |
| Light KPI habits #FBBF24 on #FEF3C7 | 1.50 | 3.0 |
| White on success #22C55E | 2.28 | 4.5 |
| Light status #16A34A on #FFFFFF | 3.30 | 4.5 |
| White on primary #3B82F6 | 3.68 | 4.5 |
| Dark dashboard subtitle #64748B on #0F172A | 3.75 | 4.5 |

## Refresh cost, measured
WSL2, Python 3.14, synthetic rows, database and managers only (no charts or widgets). Single runs, so treat as order of magnitude.
| Finance rows | Cold refresh | Warm refresh |
|---|---|---|
| 500 | 0.4 s | 0.12 s |
| 2,000 | 2.3 s | 0.45 s |
| 5,000 | 3.5 s | 1.0 s |

A warm refresh still does one full decrypt, because `HabitManager.analyze_patterns` calls `db.get_balance()` and skips the cache.
