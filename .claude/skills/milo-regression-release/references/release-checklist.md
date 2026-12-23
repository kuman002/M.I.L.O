# Release checklist (state at commit 1ce6700)

| Check | State |
|---|---|
| Clean install starts | blocked: `google-api-python-client`, `google-auth-oauthlib` and `matplotlib` are imported unguarded and not listed |
| Automation available | blocked: `pywinauto` is not listed, and `rpa_service.py` turns all automation off without it |
| Dependencies pinned or locked | no |
| Unused packages removed | `openai-whisper`, `torchaudio`, `sounddevice` and `thefuzz` are not imported directly in `src/`; `rapidfuzz` is used but only arrives through `thefuzz[speedup]` |
| Scripts match the application | no: Vosk checks, undefined conda environment |
| Windows | intended platform |
| Linux and macOS | blocked: `app_launcher.py` imports `winreg` unguarded, although INSTALLATION.md lists both |
| Runs from any folder | no: `data/` paths are relative |
| Database backup and restore | none |
| Vault key backup, rotation, recovery | none |
| Schema version | none |
| Logs for support | none: `print` only |
| Installer or signed package | none |
| Models pinned to a revision | no |
| Rollback plan | none |
| Docs match the code | no: README names files that are not in the repository and commands that do not work (`complete task 1`, `check balance` typed) |

For each line record the command or file that proves it. "Not checked" is a valid result; an assumed pass is not.
