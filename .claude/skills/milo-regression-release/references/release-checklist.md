# Release checklist (state after Phase A1; other rows from commit 1ce6700)

| Check | State |
|---|---|
| Clean install starts | yes: `scripts/setup.ps1`, then `python tests/startup_cycle.py` |
| Automation available | packages declared, including `pywinauto`; real clicks and typing not tested |
| Dependencies pinned or locked | yes: `requirements.txt` and hashed `requirements.lock` |
| Unused packages removed | yes: `openai-whisper`, `torchaudio`, `sounddevice`, `thefuzz`, and `sqlite3-binary`, which does not exist on PyPI |
| Scripts match the application | yes: `setup.ps1`, `run.ps1`, `check_deps.ps1`, `run.bat`, `launch_milo.bat` |
| Windows | intended platform |
| Linux and macOS | blocked: `app_launcher.py` imports `winreg` unguarded, and the documents now say Windows only |
| Runs from any folder | no: `data/` paths are relative |
| Database backup and restore | manual: `scripts/backup.py`, encrypted, drill in `tests/test_backup.py`; no automatic backup and no button in the window |
| Vault key backup, rotation, recovery | the key is inside each backup; no rotation, no recovery without a backup |
| Schema version | `SCHEMA_VERSION` in `src/database/database.py`, stored as `user_version`; raise it with every table change |
| Logs for support | none: `print` only |
| Installer or signed package | none |
| Known vulnerabilities | pillow 13.0.0, CVE-2026-137940, no fix version yet; MILO does not use the affected image maths |
| Unmaintained packages | `langchain-community` archived; `PyAutoGUI`, `PyGetWindow`, `word2number` without updates for over 2 years |
| Models pinned to a revision | no |
| Rollback plan | none |
| Docs match the code | partly: setup and testing are correct, but the README lists commands that do not work (`complete task 1`, `check balance` typed) |

For each line record the command or file that proves it. "Not checked" is a valid result; an assumed pass is not.
