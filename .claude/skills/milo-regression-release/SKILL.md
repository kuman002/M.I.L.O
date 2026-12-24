---
name: milo-regression-release
description: Plans and runs safe regression tests for M.I.L.O. and checks release readiness - which tests touch the microphone, desktop or real data, missing coverage, dependency manifest, install and launch scripts, backup, rollback and docs. Use before running the test suite, when adding tests, changing requirements.txt or scripts, preparing a release or installer, or when a fresh install or launch fails.
---

# M.I.L.O. regression and release

## Scope
Test safety, coverage and shipping. Finding defects inside a component belongs to the matching `milo-*` skill.

## Verified context
- Tests are in `tests/`; `pytest.ini` sets PyQt5. There is no CI, no type or lint configuration.
- Supported and tested: Windows, 64-bit Python 3.11. `requirements.txt` holds direct dependencies with exact versions, `requirements.lock` everything with hashes, `requirements-dev.txt` the test tools. Edit the first, then rebuild the lock with the command in `INSTALLATION.md`.
- `scripts/setup.ps1` installs the lock into `venv\` or the active conda environment. All launchers prefer `venv\`.
- `tests/test_dependencies.py` checks declared imports, pins, the lock, optional fallbacks, script syntax and one real start and stop.
- Keep `.ps1` files ASCII. Windows PowerShell 5.1 reads UTF-8 without a BOM as ANSI, and a tick mark then breaks parsing.

## Procedure
1. Classify each test you will run with [references/test-safety.md](references/test-safety.md). Read any new test before running it.
2. Copy `src/` and `tests/` to a temporary folder and run there. `Database()` writes `assets/.vault_key` next to the source and GUI tests write `data/` in the working directory.
3. Run in parts with a timeout and report passed, failed, skipped and not run separately. A skipped test is not a pass.
4. For each fix, add the failing case first. If the finding is already in `tests/test_open_findings.py`, fix the code until strict xfail reports XPASS, then remove its `finding` marker. Never loosen the assertion. Take phrases and scenarios from the relevant `milo-*` reference.
5. Before a release, complete the checklist with evidence for each line.

Ask before installing packages or tools. Do not use a real microphone, webcam, keyboard automation, account or `data/` folder.

## Security and performance
- Release artifacts must not contain `.env`, `data/`, `assets/.vault_key*`, `.pin_*`, `.eagle_profile` or `.intruder/`.
- Record startup time and refresh time per release on one named computer.

## Severity
- Critical: a release loses or exposes user data.
- High: a clean install does not start; a test can act on the real desktop or data.
- Medium: missing coverage for money, reminders, unlock or migrations; unpinned dependencies.
- Low: outdated documentation.

## Verification
State the interpreter, operating system and stubs used. Results from stubbed imports show logic only, not compatibility with the real library.

## Plugins
- `ecc:python-testing`, `ecc:ai-regression-testing` and `ecc:windows-desktop-e2e` for how to write tests. `ecc:verification-loop` before a pull request.
- `supply-chain-risk-auditor:supply-chain-risk-auditor` for dependencies; `static-analysis:semgrep` and `static-analysis:codeql` for code.
- `post-patch-validation:post-patch-validation` after a security fix.
- Trail of Bits property-based testing is not among the installed plugins. Hypothesis fits amount and date parsing if approved.

## Tools
- On the original development computer, Semgrep, Gitleaks and uv are in WSL under `~/.local/bin`, which a non-login shell does not have on its PATH. Look there before reporting them missing.
- Bandit, Ruff, mypy, pip-audit and CodeQL are not project dependencies. Run them from a throwaway environment, with approval.
- The Semgrep skill runner fails silently in WSL when its scripts have Windows line endings. Run a normalised copy and check that a result file exists.

## Output
Table: check, command, environment, result, evidence. Then blockers, then gaps ordered by data risk.

## Done when
Each checklist line has a result or a reason it was not checked, and no safe test was left out without saying so.
