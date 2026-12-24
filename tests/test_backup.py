"""Backup and restore (REL-04). Synthetic data in temporary folders only."""

import shutil
import sqlite3
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

import backup  # noqa: E402
from core import security  # noqa: E402
from database.database import SCHEMA_VERSION, Database  # noqa: E402

PASSPHRASE = "a synthetic passphrase"


class Place:
    """One MILO folder: a database and its key file."""

    def __init__(self, root):
        self.db_path = root / "data" / "milo.db"
        self.key_path = root / "assets" / ".vault_key"
        self.key_path.parent.mkdir(parents=True)

    def open(self, monkeypatch):
        monkeypatch.setattr(security.DataVault.__init__, "__defaults__", (str(self.key_path),))
        return Database(str(self.db_path))

    def files(self):
        return {p: p.read_bytes() for p in self.db_path.parent.parent.rglob("*") if p.is_file()}


@pytest.fixture(autouse=True)
def no_real_key(monkeypatch, tmp_path):
    monkeypatch.delenv("VAULT_MASTER_KEY", raising=False)
    monkeypatch.setattr(security, "_load_env_file", lambda base_dir: None)
    monkeypatch.setattr(backup, "ROOT", tmp_path / "no-env-file-here")
    monkeypatch.setattr(security, "SCRYPT_N", 2**10)  # fast key derivation for tests


@pytest.fixture
def old(tmp_path, monkeypatch):
    place = Place(tmp_path / "old")
    db = place.open(monkeypatch)
    db.add_transaction("income", "salary", 2500.75, "synthetic")
    db.add_transaction("expense", "food", 100.25, "synthetic")
    db.add_task("first title")
    db.add_habit("walk")
    db.close()
    return place


def make(place, folder):
    return backup.create(place.db_path, place.key_path, PASSPHRASE, folder)


def test_restore_drill_on_an_empty_computer(old, tmp_path, monkeypatch):
    saved = make(old, tmp_path / "usb")
    new = Place(tmp_path / "new")
    assert backup.restore(saved, PASSPHRASE, new.db_path, new.key_path) is None

    db = new.open(monkeypatch)
    assert db.get_balance() == 2400.5
    assert {t["category"] for t in db.get_all_transactions()} == {"salary", "food"}
    assert [t["title"] for t in db.get_tasks()] == ["first title"]
    assert [h["name"] for h in db.get_habits()] == ["walk"]
    db.close()


def test_backup_while_milo_is_open_has_the_latest_rows(old, tmp_path, monkeypatch):
    db = old.open(monkeypatch)
    db.add_transaction("income", "gift", 10.0, "still in the WAL file")
    saved = make(old, tmp_path / "usb")
    db.close()
    new = Place(tmp_path / "new")
    backup.restore(saved, PASSPHRASE, new.db_path, new.key_path)
    db = new.open(monkeypatch)
    assert db.get_balance() == 2410.5
    db.close()


def test_backup_file_reveals_nothing(old, tmp_path):
    content = make(old, tmp_path / "usb").read_bytes()
    for secret in (security.read_key_file(old.key_path), b"first title", b"SQLite format", b"milo.db"):
        assert secret not in content


def test_restore_keeps_the_replaced_data(old, tmp_path, monkeypatch):
    saved = make(old, tmp_path / "usb")
    current = Place(tmp_path / "current")
    db = current.open(monkeypatch)
    db.add_transaction("income", "newer", 7.0, "")
    db.close()
    current_key = current.key_path.read_bytes()

    kept = backup.restore(saved, PASSPHRASE, current.db_path, current.key_path)

    assert (kept / ".vault_key").read_bytes() == current_key
    monkeypatch.setattr(security.DataVault.__init__, "__defaults__", (str(kept / ".vault_key"),))
    db = Database(str(kept / "milo.db"))
    assert db.get_balance() == 7.0
    db.close()


@pytest.fixture
def crashed(tmp_path, monkeypatch):
    """A folder MILO left without closing: the newest row is only in the -wal file."""
    live = Place(tmp_path / "live")
    db = live.open(monkeypatch)
    db.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.add_transaction("income", "only in wal", 7.0, "")
    place = Place(tmp_path / "crashed")
    place.db_path.parent.mkdir()
    for name in ("milo.db", "milo.db-wal"):
        shutil.copyfile(live.db_path.with_name(name), place.db_path.with_name(name))
    shutil.copyfile(live.key_path, place.key_path)
    db.close()
    return place


def test_leftover_wal_is_kept_and_not_applied_to_the_restored_database(old, crashed, tmp_path, monkeypatch):
    kept = backup.restore(make(old, tmp_path / "usb"), PASSPHRASE, crashed.db_path, crashed.key_path)
    assert not crashed.db_path.with_name("milo.db-wal").exists()
    db = crashed.open(monkeypatch)
    assert db.get_balance() == 2400.5
    db.close()

    # The undo steps in INSTALLATION.md
    for path in crashed.db_path.parent.glob("milo.db*"):
        path.unlink()
    for path in kept.glob("milo.db*"):
        path.rename(crashed.db_path.with_name(path.name))
    (kept / ".vault_key").replace(crashed.key_path)
    Path(security.recovery_file(crashed.key_path)).unlink()
    db = crashed.open(monkeypatch)
    assert db.get_balance() == 7.0
    db.close()


@pytest.mark.parametrize("step", ["milo.db.restoring", ".vault_key.restoring", ".vault_key_recovery.restoring"])
def test_old_files_are_safe_before_any_change_and_ctrl_c_is_undone(old, crashed, tmp_path, monkeypatch, step):
    saved = make(old, tmp_path / "usb")
    before = crashed.files()
    real_replace = backup.os.replace

    def interrupt(source, target):
        (kept,) = crashed.db_path.parent.glob("before-restore-*")
        assert {p.name: p.read_bytes() for p in kept.iterdir()} == {p.name: c for p, c in before.items()}
        if Path(source).name == step:
            raise KeyboardInterrupt
        real_replace(source, target)

    monkeypatch.setattr(backup.os, "replace", interrupt)
    with pytest.raises(KeyboardInterrupt):
        backup.restore(saved, PASSPHRASE, crashed.db_path, crashed.key_path)
    assert crashed.files() == before


@pytest.mark.parametrize("content", [b"", b"SQLite format 3\0" + b"x" * 5000])
def test_empty_or_damaged_database_is_not_backed_up(old, tmp_path, content):
    old.db_path.write_bytes(content)
    with pytest.raises(backup.BackupError):
        make(old, tmp_path / "usb")
    assert not (tmp_path / "usb").exists()


def test_index_that_lost_its_rows_is_found(old, tmp_path):
    conn = sqlite3.connect(old.db_path)
    page = conn.execute("SELECT rootpage FROM sqlite_master WHERE type = 'index' AND tbl_name = 'tasks'").fetchone()[0]
    size = conn.execute("PRAGMA page_size").fetchone()[0]
    conn.close()
    with open(old.db_path, "r+b") as f:
        f.seek((page - 1) * size)
        f.write(b"\x0a\0\0\0\0" + size.to_bytes(2, "big") + b"\0")  # header of an empty index page
    with pytest.raises(backup.BackupError, match="is damaged"):
        make(old, tmp_path / "usb")


def test_backup_that_was_not_written_correctly_is_refused(old, tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "_write", lambda path, content: path.write_bytes(content[:-9]))
    with pytest.raises(backup.BackupError):
        make(old, tmp_path / "usb")
    assert not list((tmp_path / "usb").iterdir())


@pytest.mark.parametrize("line", ["VAULT_MASTER_KEY={}", "export VAULT_MASTER_KEY={}", "VAULT_MASTER_KEY={} # note"])
def test_key_in_the_env_file_is_read_like_milo_reads_it(old, tmp_path, monkeypatch, line):
    saved = make(old, tmp_path / "usb")
    monkeypatch.setenv("VAULT_MASTER_KEY", "")  # restores the environment after the test
    monkeypatch.delenv("VAULT_MASTER_KEY")
    (tmp_path / ".env").write_text(line.format(Fernet.generate_key().decode()), encoding="utf-8")
    monkeypatch.setattr(backup, "ROOT", tmp_path)
    with pytest.raises(backup.BackupError, match="VAULT_MASTER_KEY"):
        backup.restore(saved, PASSPHRASE, old.db_path, old.key_path)


@pytest.mark.parametrize("damage", ["passphrase", "changed", "cut", "other file"])
def test_bad_backup_changes_nothing(old, tmp_path, damage):
    saved = make(old, tmp_path / "usb")
    content = saved.read_bytes()
    if damage == "changed":
        saved.write_bytes(content[:-50] + b"AAAA" + content[-46:])
    elif damage == "cut":
        saved.write_bytes(content[:200])
    elif damage == "other file":
        saved.write_bytes(b"not a backup")
    before = old.files()
    with pytest.raises(backup.BackupError):
        backup.restore(saved, "wrong passphrase" if damage == "passphrase" else PASSPHRASE, old.db_path, old.key_path)
    assert old.files() == before


@pytest.mark.skipif(sys.platform != "win32", reason="Windows refuses to move an open file")
def test_restore_refuses_while_milo_is_open(old, tmp_path, monkeypatch):
    saved = make(old, tmp_path / "usb")
    db = old.open(monkeypatch)
    db.add_transaction("income", "gift", 1.0, "")
    with pytest.raises(backup.BackupError, match="Close MILO"):
        backup.restore(saved, PASSPHRASE, old.db_path, old.key_path)
    assert db.get_balance() == 2401.5
    db.close()
    assert not list(old.db_path.parent.glob("before-restore*"))


@pytest.mark.parametrize(
    "step, empty",
    [
        ("milo.db.restoring", False),
        (".vault_key.restoring", False),
        ("milo.db.restoring", True),
        (".vault_key.restoring", True),
        (".vault_key_recovery.restoring", False),
        (".vault_key_recovery.restoring", True),
    ],
)
def test_failed_restore_puts_everything_back(old, tmp_path, monkeypatch, step, empty):
    saved = make(old, tmp_path / "usb")
    place = Place(tmp_path / "new") if empty else old
    before = place.files()
    real_replace = backup.os.replace

    def fail_at_step(source, target):
        if Path(source).name == step:
            raise OSError("disk full")
        real_replace(source, target)

    monkeypatch.setattr(backup.os, "replace", fail_at_step)
    with pytest.raises(backup.BackupError, match="undone"):
        backup.restore(saved, PASSPHRASE, place.db_path, place.key_path)
    assert place.files() == before


def test_invalid_key_file_is_reported(old, tmp_path):
    old.key_path.write_bytes(b"damaged")
    with pytest.raises(backup.BackupError, match="not a valid key"):
        make(old, tmp_path / "usb")


def test_command_line_round_trip(old, tmp_path, monkeypatch, capsys):
    def run(root, *args, answers):
        monkeypatch.setattr(backup, "ROOT", root)
        monkeypatch.setattr(sys, "argv", ["backup.py", *map(str, args)])
        monkeypatch.setattr(backup.getpass, "getpass", lambda prompt, replies=iter(answers): next(replies))
        return backup.main()

    usb = tmp_path / "usb"
    assert run(tmp_path / "old", "create", usb, answers=[PASSPHRASE, "a different one"]) == 1
    assert run(tmp_path / "old", "create", usb, answers=[PASSPHRASE, PASSPHRASE]) == 0
    (saved,) = usb.iterdir()
    new = Place(tmp_path / "new")
    assert run(tmp_path / "new", "restore", saved, answers=["wrong passphrase"]) == 1
    assert "ERROR: Wrong passphrase" in capsys.readouterr().out
    assert run(tmp_path / "new", "restore", saved, answers=[PASSPHRASE]) == 0
    assert security.read_key_file(new.key_path) == security.read_key_file(old.key_path)


def test_environment_key_that_does_not_match_is_refused(old, tmp_path, monkeypatch):
    saved = make(old, tmp_path / "usb")
    before = old.files()
    monkeypatch.setenv("VAULT_MASTER_KEY", Fernet.generate_key().decode())
    with pytest.raises(backup.BackupError, match="VAULT_MASTER_KEY"):
        backup.restore(saved, PASSPHRASE, old.db_path, old.key_path)
    assert old.files() == before


def test_backup_uses_the_environment_key(tmp_path, monkeypatch):
    key = Fernet.generate_key()
    monkeypatch.setenv("VAULT_MASTER_KEY", key.decode())
    place = Place(tmp_path / "env")
    db = place.open(monkeypatch)
    db.add_transaction("income", "salary", 5.0, "")
    db.close()
    saved = make(place, tmp_path / "usb")
    monkeypatch.delenv("VAULT_MASTER_KEY")
    new = Place(tmp_path / "new")
    backup.restore(saved, PASSPHRASE, new.db_path, new.key_path)
    assert security.read_key_file(new.key_path) == key


def test_backup_with_the_wrong_key_warns(old, tmp_path, capsys):
    old.key_path.write_bytes(Fernet.generate_key())
    make(old, tmp_path / "usb")
    assert "2 finance record(s) cannot be read" in capsys.readouterr().out


def test_backup_needs_a_database_and_a_key(old, tmp_path):
    with pytest.raises(backup.BackupError, match="database"):
        backup.create(tmp_path / "none.db", old.key_path, PASSPHRASE, tmp_path)
    old.key_path.unlink()
    with pytest.raises(backup.BackupError, match="key"):
        make(old, tmp_path / "usb")
    assert not (tmp_path / "usb").exists()


def test_schema_version_is_stored_and_a_newer_backup_is_refused(old, tmp_path):
    conn = sqlite3.connect(old.db_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    conn.close()
    saved = make(old, tmp_path / "usb")
    new = Place(tmp_path / "new")
    with pytest.raises(backup.BackupError, match="newer"):
        backup.restore(saved, PASSPHRASE, new.db_path, new.key_path)
    assert not new.db_path.exists()


def test_old_database_without_a_version_can_be_restored(old, tmp_path, monkeypatch):
    conn = sqlite3.connect(old.db_path)
    conn.execute("PRAGMA user_version = 0")
    conn.execute("UPDATE tasks SET title = 'edited title'")
    conn.commit()
    conn.close()
    new = Place(tmp_path / "new")
    backup.restore(make(old, tmp_path / "usb"), PASSPHRASE, new.db_path, new.key_path)
    db = new.open(monkeypatch)
    assert db.get_balance() == 2400.5
    assert db.conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    db.close()


def test_short_passphrase_is_refused(old, tmp_path):
    with pytest.raises(backup.BackupError, match="12"):
        backup.create(old.db_path, old.key_path, "short", tmp_path / "usb")
