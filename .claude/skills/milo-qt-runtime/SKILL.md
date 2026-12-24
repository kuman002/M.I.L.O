---
name: milo-qt-runtime
description: Reviews M.I.L.O.'s PyQt5 runtime behaviour - event loop blocking, worker threads, signals, the 30-second refresh timer, modal dialogs, shutdown, startup time, theming and accessibility. Use for changes under src/gui, threads or timers, text-to-speech calls from the GUI, or symptoms such as a frozen window, a window that never appears, repeated reminder popups, a wrong microphone status, slow start, unreadable light theme or controls the keyboard cannot reach.
---

# M.I.L.O. Qt runtime and UI

## Scope
What runs on which thread, when, and what the user sees. Correctness of stored values belongs to `milo-data-integrity`.

## Verified context
- `MainWindow` in `src/gui/main_window.py` builds everything in `__init__`: the PIN dialog first, then database, speech, app discovery, Whisper, tabs and timer.
- `refresh_timer` (30 s) calls `refresh_all`: rebuilds every table and chart, checks reminders, recomputes the dashboard, all on the GUI thread.
- `_run_assistant_command_async` is the correct worker pattern: a thread runs the command and `VoiceCommandEmitter` signals return the result.
- Exceptions to it: voice ADD_TASK and ADD_EXPENSE, calibration, enrollment, and `tts.speak(..., wait=True)` in `check_reminders`.
- PyQt5 is pinned to 5.15.11. Never use 5.15.12: see "PyQt5 versions" in [references/patterns.md](references/patterns.md).
- `dashboard_tab.py` and `dashboards.py` use inline colours. `src/gui/styles.py` is not imported.

## Procedure
1. List each call in the change that can take more than about 50 ms: model, microphone, network, OCR, full finance decrypt, `speak(wait=True)`. It must not run on the GUI thread.
2. For worker code, confirm it touches no widget and that results return through a signal. Each thread has its own database connection; never pass a cursor between threads.
3. For timer handlers, ask what happens if the timer fires again while a modal dialog is open. `exec_`, `QMessageBox` and `processEvents` all allow it.
4. For lifecycle, check order at start, on PIN cancel and in `closeEvent` with a worker still running.
5. For UI, check: failed saves are shown, destructive dialogs default to No and name the item, icon buttons have accessible names, focus is visible, both themes meet 4.5:1 for text and 3:1 for large text and controls.
6. Compare with [references/patterns.md](references/patterns.md).

## Security and performance
- Nothing personal may be shown or spoken before unlock.
- Startup work and measured refresh cost are in the reference. Quote numbers only with their environment.

## Severity
- High: freeze over 1 s in normal use, re-entrant writes or dialogs, status that hides a live microphone, controls unusable by keyboard for a core task.
- Medium: contrast failures, lost focus on refresh, missing error state.
- Low: visual inconsistency.

## Verification
Use `pytest-qt` with a fake recognizer, speech and database, as in `tests/test_gui_automation_qt.py`. That test still builds a real `Database()`, `TextToSpeech` and app discovery, so run it only in an isolated copy. For start and stop, run `python tests/startup_cycle.py`; it uses a temporary folder and no devices.

## Plugins
- `ecc:a11y-architect` agent for accessibility; `ecc:windows-desktop-e2e` when end-to-end tests are wanted.
- `ecc:performance-optimizer` can edit files; ask it for analysis only.
- Trail of Bits has no Qt-specific capability installed.

## Output
Per finding: ID, severity, confidence, `file:line`, thread, trigger -> what the user sees, fix, test. Mark visual claims not seen in a running app as estimated.

## Done when
Every slow call has a named thread, every timer path has a re-entrancy answer, and changed screens were checked in both themes and by keyboard, or that is listed as not verified.
