"""Back up and restore MILO's database together with the key that decrypts it.

    python scripts/backup.py create <folder>
    python scripts/backup.py restore <file>
    python scripts/backup.py restore-key <file>

The backup is one file, encrypted with a passphrase. It holds the database and the vault key,
not the PIN, voice profile, Google login or webcam photos.
"""

import argparse
import getpass
import io
import os
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from core import security  # noqa: E402
from database.database import SCHEMA_VERSION  # noqa: E402

MAGIC = b"MILOBAK1"


class BackupError(Exception):
    """A problem the user can act on."""


def _environment_key() -> bytes:
    # Same order as MILO: main.py, then DataVault. They read some .env files differently.
    load_dotenv(ROOT / ".env")
    return security.environment_key()


def _write(path: Path, content: bytes) -> None:
    with open(path, "wb") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())  # on the drive, not only in the Windows cache


def _connect(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=rw", uri=True)


def _check(path: Path, key: bytes) -> int:
    """Raise if the database is damaged. Return how many finance records the key cannot read."""
    conn = _connect(path)
    try:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BackupError("The database is damaged.")
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'finances'").fetchone():
            raise BackupError("This is not a MILO database. It has no finances table.")
        try:
            vault = Fernet(key)
        except ValueError:
            raise BackupError("The vault key is not a valid key.") from None
        unreadable = 0
        for (amount,) in conn.execute("SELECT amount FROM finances"):
            if str(amount).startswith("gAAAA"):
                try:
                    vault.decrypt(amount.encode())
                except InvalidToken:
                    unreadable += 1
        return unreadable
    except sqlite3.DatabaseError as e:
        raise BackupError(f"The database cannot be read: {e}") from e
    finally:
        conn.close()


def _warn(unreadable: int) -> None:
    if unreadable:
        print(f"WARNING: {unreadable} finance record(s) cannot be read with the current vault key.")


def _read(file: Path, passphrase: str) -> tuple[bytes, bytes]:
    content = Path(file).read_bytes()
    if not content.startswith(MAGIC):
        raise BackupError("This is not a MILO backup file.")
    salt, token = content[len(MAGIC) : len(MAGIC) + 16], content[len(MAGIC) + 16 :]
    try:
        with zipfile.ZipFile(io.BytesIO(security.passphrase_cipher(passphrase, salt).decrypt(token))) as archive:
            return archive.read("milo.db"), archive.read("vault.key")
    except InvalidToken:
        raise BackupError("Wrong passphrase, or the backup file is damaged.") from None


def create(db_path: Path, key_path: Path, passphrase: str, folder: Path) -> Path:
    """Write a verified backup into folder. MILO may stay open."""
    if len(passphrase) < security.MIN_PASSPHRASE:
        raise BackupError(f"Use a passphrase of at least {security.MIN_PASSPHRASE} characters.")
    if not Path(db_path).is_file():
        raise BackupError(f"There is no database at {db_path}.")
    try:
        key = _environment_key() or security.read_key_file(key_path)
    except security.KeyUnreadable as e:
        raise BackupError(f"{e} Without it the finances cannot be read.") from e

    with tempfile.TemporaryDirectory() as temp:
        copy = Path(temp) / "milo.db"
        source, target = _connect(db_path), sqlite3.connect(copy)
        try:
            source.backup(target)  # a consistent copy, including rows still in the WAL file
            target.execute("PRAGMA journal_mode=DELETE")
        except sqlite3.Error as e:
            raise BackupError(f"The database cannot be read: {e}") from e
        finally:
            target.close()
            source.close()
        _warn(_check(copy, key))
        database = copy.read_bytes()

    # shortcut: the backup is built in memory, stream it if databases reach hundreds of MB
    plain = io.BytesIO()
    with zipfile.ZipFile(plain, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("milo.db", database)
        archive.writestr("vault.key", key)
    salt = os.urandom(16)

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"milo-{datetime.now():%Y%m%d-%H%M%S-%f}.milobackup"
    unfinished = file.with_suffix(".unfinished")
    try:
        _write(unfinished, MAGIC + salt + security.passphrase_cipher(passphrase, salt).encrypt(plain.getvalue()))
        if _read(unfinished, passphrase) != (database, key):
            raise BackupError("The backup could not be read back. Try another drive.")
        os.replace(unfinished, file)
    finally:
        unfinished.unlink(missing_ok=True)
    return file


def _refuse_other_environment_key(key: bytes) -> None:
    environment_key = _environment_key()
    if environment_key and environment_key != key:
        raise BackupError(
            "VAULT_MASTER_KEY is set to a different key, so the restored finances could not be read. "
            "Remove it from .env or the environment, keep a copy, and run restore again."
        )


def restore_key(file: Path, passphrase: str, db_path: Path, key_path: Path) -> None:
    """Take only the key from a backup and keep the current database."""
    _, key = _read(file, passphrase)
    _refuse_other_environment_key(key)
    if not Path(db_path).is_file():
        raise BackupError(f"There is no database at {db_path}. Use restore.")
    if _check(db_path, key):
        raise BackupError("The current database was encrypted with another key. Nothing was changed.")
    Path(key_path).parent.mkdir(parents=True, exist_ok=True)
    try:
        security.write_recovery(passphrase, key, key_path)
        security.write_key(key, key_path)
    except security.KeyUnreadable as e:
        raise BackupError(str(e)) from e


def restore(file: Path, passphrase: str, db_path: Path, key_path: Path) -> Path | None:
    """Replace the database and key. Return the folder that now holds the previous ones, if any."""
    db_path, key_path = Path(db_path), Path(key_path)
    database, key = _read(file, passphrase)
    _refuse_other_environment_key(key)

    db_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    recovery_path = Path(security.recovery_file(key_path))
    new_db, new_key, new_recovery = (Path(f"{path}.restoring") for path in (db_path, key_path, recovery_path))
    try:
        _write(new_db, database)
        # Locked to this Windows account. The backup's passphrase becomes the recovery passphrase.
        _write(new_key, security.lock_key(key))
        _write(new_recovery, security.seal_recovery(passphrase, key))
        _warn(_check(new_db, key))
        conn = _connect(new_db)
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        conn.close()
        if version > SCHEMA_VERSION:
            raise BackupError("This backup was made by a newer version of MILO. Update MILO first.")
        return _install([(new_db, db_path), (new_key, key_path), (new_recovery, recovery_path)])
    except security.KeyUnreadable as e:
        raise BackupError(str(e)) from e
    finally:
        new_db.unlink(missing_ok=True)
        new_key.unlink(missing_ok=True)
        new_recovery.unlink(missing_ok=True)


def _install(files: list[tuple[Path, Path]]) -> Path | None:
    """Swap in the new files. The old ones are copied first, so a crash at any point cannot lose them."""
    db_path = files[0][1]
    wal, shm = Path(f"{db_path}-wal"), Path(f"{db_path}-shm")
    old = [path for path in (wal, shm, *(path for _, path in files)) if path.exists()]
    kept = db_path.parent / f"before-restore-{datetime.now():%Y%m%d-%H%M%S-%f}"
    try:
        if old:
            kept.mkdir()
            for path in old:
                _write(kept / path.name, path.read_bytes())
            print(f"The previous data is in {kept}")
            print("If the restore is interrupted, run it again before you start MILO.")
        # Windows refuses these steps while MILO has the database open.
        # An old -wal file must never stay beside the restored database.
        wal.unlink(missing_ok=True)
        shm.unlink(missing_ok=True)
        for new, path in files:
            os.replace(new, path)
    except BaseException as e:  # also Ctrl+C
        try:
            for new, path in files:
                if not new.exists():  # it was already moved into place
                    path.unlink(missing_ok=True)
            for path in old:
                if not path.exists():
                    _write(path, (kept / path.name).read_bytes())
            if kept.exists():
                shutil.rmtree(kept)
        except OSError as undo_error:
            raise BackupError(
                f"Restore failed. Close MILO. Your previous data is in {kept}. "
                f"INSTALLATION.md explains how to put it back. ({undo_error})"
            ) from e
        if isinstance(e, PermissionError):
            raise BackupError(f"Close MILO and run restore again. Nothing was changed. ({e})") from e
        if isinstance(e, OSError):
            raise BackupError(f"Restore failed and was undone: {e}") from e
        raise
    return kept if old else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Back up or restore MILO's data.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create", help="write an encrypted backup").add_argument("folder", type=Path)
    commands.add_parser("restore", help="restore a backup; close MILO first").add_argument("file", type=Path)
    help_text = "take only the key from a backup and keep the current data; close MILO first"
    commands.add_parser("restore-key", help=help_text).add_argument("file", type=Path)
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")  # folder names may not fit the console's character set
    places = (ROOT / "data" / "milo.db", ROOT / "assets" / ".vault_key")
    try:
        passphrase = getpass.getpass("Backup passphrase: ")
        if args.command == "create":
            if passphrase != getpass.getpass("Repeat the passphrase: "):
                raise BackupError("The passphrases differ.")
            print(f"Backup written: {create(*places, passphrase, args.folder)}")
            print("Keep the passphrase safe. Without it nobody can open this backup.")
        elif args.command == "restore-key":
            restore_key(args.file, passphrase, *places)
            print("Key restored. This passphrase is now also your recovery passphrase.")
        else:
            kept = restore(args.file, passphrase, *places)
            print("Restore complete. Start MILO and check your data.")
            print("This passphrase is now also your recovery passphrase.")
            if kept:
                print(f"Then delete {kept}. It can hold readable data and the old vault key.")
    except (BackupError, OSError) as e:
        print(f"ERROR: {e}")
        return 1
    except KeyboardInterrupt:
        print("Cancelled.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
