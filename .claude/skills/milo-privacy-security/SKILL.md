---
name: milo-privacy-security
description: Reviews M.I.L.O.'s local security boundary and privacy promises - PIN lock, vault key, field encryption, plaintext copies, OAuth token, pickle files, webcam intruder photos, voice profiles, console output and network egress against the offline-first claim. Use for changes to security.py, google_service.py, startup or unlock order, logging, anything stored under assets/ or data/, a new network call, or privacy and security wording in the README.
---

# M.I.L.O. privacy and security

## Scope
Who can read or change the user's data on this computer, and what leaves it. Command authorization belongs to `milo-command-safety`; speaker verification logic to `milo-voice-ml`.

## Threat model
State which attacker a finding needs. (a) Someone at the unlocked desktop. (b) Someone with a copy of the folder, such as a backup, sync or stolen disk. (c) Audio near the microphone. (d) A malicious file placed in `data/`. (e) Malware as the same user: out of reach for this design, so do not rate it above Low on its own.

## Verified context
- `PinManager`, `DataVault` and `capture_intruder` are in `src/core/security.py`. PBKDF2-SHA256, 200,000 rounds, random salt, constant-time compare. Fernet for fields.
- The key comes from `VAULT_MASTER_KEY`, or from `assets/.vault_key` locked with Windows DPAPI (`lock_key`, prefix `MILOKEY1`). A file without the prefix is the readable format from before phase A5.
- `assets/.vault_key_recovery` holds the key sealed with a passphrase (scrypt). `MainWindow._ensure_key` locks the key only after this copy exists; `_recover` uses it when the key does not open or fit the data, or when the PIN file is missing.
- DPAPI does not stop attacker (e), or a person at the unlocked desktop who runs their own code. The PIN protects the window, not the key.
- The file permissions are left alone on purpose. A restrictive ACL would stop recovery from a new Windows profile.
- `MainWindow.__init__` shows a "MILO is locked" label and asks for the PIN first. Database, speech, assistant, voice, tabs and timer are created only after `_ensure_pin` returns True. `tests/test_unlock_and_privacy.py` checks this.
- `src/integrations/google_service.py` stores the token as a pickle and loads it at startup. Nothing calls `authenticate(interactive=True)`.
- Security files are listed in `.gitignore`. No secrets were found in history at 1ce6700 using pattern matching.

## Procedure
1. Update the data inventory in [references/data-inventory.md](references/data-inventory.md) for each new or changed item: place, protection, retention, deletion.
2. For encrypted data, search for a second plaintext copy: `log_activity`, `print`, caches, speech, WAL files.
3. For authentication changes, check first run, wrong PIN, cancel, missing hash or salt file, restart, idle, and everything that runs before unlock.
4. For network calls, record destination, data sent, trigger and consent, then compare with the README wording.
5. For loaders, reject `pickle` on files under `data/`; Google credentials support JSON.
6. Compare with [references/patterns.md](references/patterns.md).

Never open real `data/`, `assets/.vault_key`, `.eagle_profile`, `.intruder/` or tokens. Check existence only, and redact values in reports.

## Performance
Field encryption costs a full decrypt per summary. Do not propose more encrypted columns without checking who queries them.

## Severity
- Critical: remote or bystander access to data or code execution in normal use.
- High: a stated protection does not hold for attacker (a), (b) or (c).
- Medium: exposure that needs file write access or unusual timing; undisclosed egress or retention.
- Low: hardening and attacker (e).

## Verification
Temporary folders and generated keys only. Test deletion of `.pin_hash`, a wrong key, and a corrupt ciphertext.

## Plugins
- `/insecure-defaults:audit src`, then the `ecc:security-reviewer` agent, asked to refute each High. Use `fp-check:fp-check` only if the session lists it.
- Scanners and where they are installed: see "Tools" in `milo-regression-release`. `supply-chain-risk-auditor:supply-chain-risk-auditor` for dependencies.

## Output
Per finding: ID, severity, confidence, `file:line`, attacker (a-e), evidence, impact, fix, migration for existing users, test. Mark claims that need hardware or an account as not verified.

## Done when
The inventory matches the code, each High names its attacker and survived an attempt to disprove it, and README privacy statements were rechecked.
