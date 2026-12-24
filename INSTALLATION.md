# MILO Installation Guide

## Supported systems

| Item | Status |
|---|---|
| Windows 11, 64-bit, Python 3.11 | Tested (Python 3.11.18) |
| Windows 10, 64-bit, Python 3.11 | Expected to work, not tested |
| Python 3.10 or older | Not supported: NumPy, scikit-learn and torch need 3.11 |
| Python 3.12 or newer | Not tested; the lock file is for 3.11 |
| Linux, macOS | Not supported: app discovery uses the Windows registry (`winreg`) at startup |

You also need about 3 GB of free disk space, and internet access for the installation and the first voice model download (about 150 MB). A microphone is optional.

## Install

1. Install 64-bit [Python 3.11](https://www.python.org/downloads/).
2. In PowerShell, in the project folder:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

This creates `venv\` and installs the exact versions in `requirements.lock`, checking each file's hash. If Python 3.11 is not found, add its path: `-Python C:\path\to\python.exe`.

### With conda

Setup installs into the active conda environment instead of creating `venv\`. Delete an existing `venv\` first, because MILO starts with it whenever it exists:

```powershell
conda create -n milo_stable python=3.11
conda activate milo_stable
.\scripts\setup.ps1
```

### Manually

```powershell
py -3.11 -m venv venv
venv\Scripts\python -m pip install --require-hashes -r requirements.lock
```

Limits of the hash check: a few small packages (such as PyAutoGUI and word2number) are built from source, and pip downloads their build tools without a hash. The GPU and test packages below are pinned but not hash-checked.

## Start

Any of these works. All use `venv\` if it exists.

```powershell
.\launch_milo.bat
```

```powershell
.\scripts\run.ps1
```

The first start after installing is much slower than later ones, because Windows reads and scans several thousand new files. On the test computer it took 96 seconds, later starts 12 to 27. Wait; the window has not hung.

## Back up and restore

Write a backup to another drive. MILO may stay open:

```powershell
.\venv\Scripts\python.exe scripts\backup.py create E:\milo-backups
```

Restore it, on this or another computer. Close MILO first:

```powershell
.\venv\Scripts\python.exe scripts\backup.py restore E:\milo-backups\<file>.milobackup
```

If the current data is fine and only the key is lost, take only the key from the backup. Close MILO first:

```powershell
.\venv\Scripts\python.exe scripts\backup.py restore-key E:\milo-backups\<file>.milobackup
```

With conda, activate `milo_stable` and use `python` instead of `.\venv\Scripts\python.exe`.

- The file is encrypted with a passphrase of at least 12 characters. If you lose the passphrase, nobody can open the backup.
- It contains the database (tasks, finances, habits, reminders, activity) and the key that decrypts the finances. It does not contain the PIN, voice profile, Google login, webcam photos or `.env`. On a new computer, MILO asks for this passphrase and then for a new PIN. After a restore, the passphrase of the backup is also your recovery passphrase.
- Restore first checks the backup. It then copies the current database, key and recovery copy to `data\before-restore-<date>` before it replaces them. That folder is not encrypted, so delete it when you no longer need it.
- To undo a restore, close MILO and delete `milo.db`, `milo.db-wal` and `milo.db-shm` in `data`. Then move every `milo.db*` file from the `before-restore` folder to `data`, delete `.vault_key` and `.vault_key_recovery` in `assets`, and move the ones from that folder to `assets`.
- If a restore is interrupted, for example by a power cut, run it again before you start MILO.
- If `VAULT_MASTER_KEY` is set to a different key, restore stops and says so.
- There are no automatic backups.

## Vault key, PIN and recovery passphrase

The vault key in `assets\.vault_key` decrypts your finances. MILO locks it to your Windows account, so nobody can read the finances in a copied folder. Tasks, habits and reminders are not encrypted.

- MILO asks once for a recovery passphrase of at least 12 characters and stores a second copy of the key, encrypted with it, in `assets\.vault_key_recovery`. If you cancel, the key stays readable and MILO asks again at the next start.
- On another Windows account or computer, copy the whole folder, start MILO, and enter the PIN and then the recovery passphrase.
- Forgotten PIN: close MILO, delete `assets\.pin_hash`, start MILO and enter the recovery passphrase. Then choose a new PIN.
- Every third wrong PIN in a row locks MILO: 5 minutes, then 10, 20 and so on, up to a day. Restarting does not reset this.
- An administrator reset of your Windows password can make the locked key unreadable. MILO then asks for the recovery passphrase.
- If MILO asks for recovery but there is no recovery copy or you lost its passphrase, and you still use the same Windows account, run `backup.py create` and then `restore` with that file. Its passphrase becomes your recovery passphrase. Anyone who can use your Windows account can do the same, so lock Windows when you leave.
- On another Windows account without the recovery passphrase, restore a backup. Without either, the finances cannot be recovered.
- A key in `VAULT_MASTER_KEY` or `.env` is not locked. Do not keep `.env` in a folder you copy or share.

## CPU and GPU

The standard installation runs on the CPU. For an NVIDIA GPU, run setup first and then replace torch with the CUDA build:

```powershell
venv\Scripts\python -m pip install torch==2.16.0+cu132 torchvision==0.29.2+cu132 --index-url https://download.pytorch.org/whl/cu132
```

MILO uses the GPU for speech recognition when `torch.cuda.is_available()` is true. This setup has not been tested on a GPU. faster-whisper may also need the NVIDIA cuBLAS and cuDNN libraries. To go back to the CPU build, delete `venv` and run setup again.

## Test

Run the full tests in a copy of the project without your `data` folder: `test_gui_automation_qt.py` opens `data\milo.db` in the current folder.

```powershell
venv\Scripts\python -m pip install -r requirements-dev.txt
```

```powershell
venv\Scripts\python -m pytest -q
```

`xfailed` tests are expected. They describe known problems that are not fixed yet, listed in `tests/test_open_findings.py`. When a problem is fixed, its test is reported as failed until its `finding` marker is removed.

Two enrollment tests open the microphone if one is connected. To check only that the application starts and closes, without devices or your data:

```powershell
venv\Scripts\python tests\startup_cycle.py
```

## Change a dependency

Edit the version in `requirements.txt`, then rebuild the lock with [uv](https://docs.astral.sh/uv/):

```powershell
uv pip compile requirements.txt --python-version 3.11 --python-platform windows --generate-hashes --no-annotate -o requirements.lock
```

Commit both files together and run the tests.

### Version decisions

| Package | Version | Reason |
|---|---|---|
| PyQt5 | 5.15.11, not 5.15.12 | 5.15.12 crashes at startup in Qt5Core, depending on the length of the install path. 5.15.11 did not crash at any tested length. |
| pveagle | 2.0.1, not 3.x | 3.x changed `create_recognizer` and `process`. With 3.x, MILO rejects every voice once a voice profile exists. |
| opencv-python-headless | instead of opencv-python | easyocr installs the headless package anyway, and both write the same `cv2` folder. MILO opens no OpenCV windows. |
| langchain-community | 0.4.2 | Upstream repository is archived. Used only as a fallback for Ollama. |
| pillow | 13.0.0 (indirect) | CVE-2026-137940 has no fix yet. It needs a crafted image and image maths that MILO does not use. |

## Troubleshooting

**See which packages are missing or have another version**

```powershell
.\scripts\check_deps.ps1
```

**The window never appears, or Python stops without a message.** Check the PyQt5 version with the command above. It must be 5.15.11.

**`running scripts is disabled on this system`.** Use `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1`, or `launch_milo.bat` to start.

**A hash mismatch during installation.** Do not bypass it. Run setup again; if it repeats, the downloaded file is not the one that was tested.

**`Access is denied` during installation.** Antivirus software may be holding a new file. Run setup again.

**Voice recognition does not work.** Check the microphone permission in Windows. The first use needs internet access to download the model to `assets\milo_brain\`.

**Voice profile.** Enroll Voice needs a Picovoice access key (`PICOVOICE_ACCESS_KEY` in `.env`). Without a saved profile, MILO accepts voice commands from anyone. With one, it accepts only that speaker, and it rejects every voice if the check cannot run.

- Enrollment records 4-second samples until the profile is complete. It stops after 10 samples in a row without progress and keeps the old profile.
- If MILO rejects your own voice, select Enroll Voice, enter your PIN, and choose Replace or Remove. The console shows the score of each rejected command and the score it needs.
- The check compares voices. It cannot detect a recording of your voice, and it scores a phrase as a whole, so someone who speaks right after you, without a pause, can be accepted with you.

**Database errors.** Close MILO and rename the `data` folder to start with an empty database. Do not delete it: it holds your only copy of your tasks, finances and reminders. Keep `assets\.vault_key` too, because finances cannot be read without it.
