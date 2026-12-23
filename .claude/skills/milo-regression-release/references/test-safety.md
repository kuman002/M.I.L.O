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
| `test_voice_kaggle_accuracy.py` | no | downloads a dataset and a model |
| `test_nlp.py` | not a test | prints only, asserts nothing, may call Ollama |
| `test_voice.py` | not a test | opens the microphone when run as a script |

# Missing coverage, by data risk
1. Money: decimals, thousands separators, NaN, string amounts, failed save shown to the user.
2. Reminders: no date, time only, tomorrow, timer firing during a dialog, before unlock.
3. Vault: wrong key, missing key with existing rows, corrupt row, plaintext copies.
4. PIN: set, wrong three times, cancel, deleted hash file.
5. LLM: malformed reply, unknown intent, null entities, timeout.
6. Database: migration from an old file, FTS integrity after update and delete, two threads writing.
7. Speaker check: all five outcomes; enrollment consumes all frames.
8. Launch: import `main` in a clean environment built only from `requirements.txt`.
