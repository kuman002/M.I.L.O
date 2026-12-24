# Test safety (commit 1ce6700)

| File | Safe? | Notes |
|---|---|---|
| `test_managers_and_database_module.py` | in a copy | temporary database, but writes `assets/.vault_key` |
| `test_nlp_parser_module.py` | yes | needs `dateparser`; the constructor may create an Ollama client, no call is made |
| `test_rpa_service_module.py` | yes | no keys are sent |
| `test_automation_modules.py` | yes | reads the active window title |
| `test_voice_recognition_module.py` | yes | skipped when voice packages are missing |
| `test_hardware_injection_module.py` | yes | model, screenshot and click are fakes |
| `test_voice_enrollment_calibration.py` | mostly | cases 01 and 05 open the real microphone when present |
| `test_gui_automation_qt.py` | in a copy | builds a real database, speech engine and app discovery, with a relative `data/` path |
| `test_dependencies.py` | yes | needs `requirements-dev.txt`; starts PowerShell only to parse the scripts |
| `test_backup.py` | yes | temporary databases and keys |
| `test_saving.py` | yes | temporary databases; amounts, rollback, 240 parallel saves |
| `test_unlock_and_privacy.py` | yes | real PIN check with temporary PIN files and scripted answers; webcam, speech and microphone are fakes; searches the database files for readable finance data |
| `test_vault_key.py` | yes | generated keys in temporary folders, real Windows DPAPI; another Windows account is simulated; speech, voice and webcam are fakes |
| `test_open_findings.py` | yes | one test per High finding, all fixed since phase A6; mark new ones as strict xfail with `@finding`; also the `test_dat01_*` form tests; builds the real window with a temporary folder |
| `test_voice_profile.py` | yes | fake voice SDK and microphone, constant values as voices; checks the logic, not the accuracy |
| `test_commands.py` | yes | golden phrases, questions and answers, delete confirmation; apps, desktop control and Google are mocks. Stand-ins for `MainWindow` methods must be module functions, because a start-up timer calls them after the test |
| `startup_cycle.py` | yes | run as a script; temporary folder and key, no devices or network |
| `test_voice_kaggle_accuracy.py` | no | downloads a dataset and a model |
| `test_nlp.py` | not a test | prints only, asserts nothing, may call Ollama |
| `test_voice.py` | not a test | opens the microphone when run as a script |

# Missing coverage, by data risk
1. Money: decimals and thousands separators in commands.
2. Reminders: no date, time only, tomorrow, timer firing during a dialog, before unlock.
3. Vault: wrong key, missing key with existing rows, corrupt row, plaintext copies.
4. PIN: set, wrong three times, cancel, deleted hash file.
5. LLM: malformed reply, unknown intent, null entities, timeout.
6. Database: migration from an old file, FTS integrity after update and delete.
7. Speaker check: all five outcomes; enrollment consumes all frames.
8. Launch: the PIN dialog, first run and voice recognizer are replaced in `startup_cycle.py`, so they have no start-up test.
