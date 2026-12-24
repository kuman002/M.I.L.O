# Patterns from this codebase (commit 1ce6700)

## Timer and modal dialog
Correct since phase A4: alerts opened by the timer go through `_show_alert`. Its `_alert_open` flag makes `check_reminders` and `check_habit_reminders` return before they read or mark anything, and a reminder is marked completed right after its popup closes. Use it for every new timer popup.
Incorrect, `check_reminders` before phase A4: reads pending rows, opens `QMessageBox.information`, speaks with `wait=True`, and only then marks the row completed. The timer fires inside the dialog's event loop and shows the same row again.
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

## PyQt5 versions
Measured on Windows 11 with Python 3.11.18, 41 consecutive install path lengths (79 to 119 characters), only PyQt5 installed:

| PyQt5 | SIP | Crashed starts |
|---|---|---|
| 5.15.12 | 12.20.2 | 62 of 123, at 25 of 41 path lengths |
| 5.15.11 | 12.17.0 | 0 of 123 |
| 5.15.11 | 12.20.2 | 0 of 82 |
| 5.15.10 | 12.17.0 | 0 of 123 |

The crash is an access violation in `VCRUNTIME140.dll`, called from `Qt5Core.dll` while `QSettings` reads a Qt resource. PyQt5 embeds a `qt.conf` with its install path as such a resource. The Qt files are the same version in all four rows, so the fault is in the PyQt5 5.15.12 build, not in MILO or SIP.
A single successful start therefore proves nothing about another folder. Before accepting a new PyQt5 version, repeat the test over many path lengths.

## Emoji output at startup
MILO prints emoji. When Windows redirects output to a file or pipe it uses cp1252, and `print` then raises UnicodeEncodeError; `NLPParser` did this during start. `main()` now sets `errors="replace"` on both streams. Code that builds `MainWindow` without `main()` is not protected. Do not force UTF-8 in a test environment, because that hides the problem.

## Start time after an install
Startup check in a new environment, without Whisper, microphone or network: first start 96 s, second 27 s, then 12 to 23 s (Windows 11, Python 3.11.18). The time goes to first imports, mostly LangChain and PyTorch. A test limit under about 3 minutes can therefore look like a hang on the first run. Do not use `faulthandler.dump_traceback_later` to investigate: in this environment it crashed Python itself in 7 of 7 runs, against 0 of 15 without it.
