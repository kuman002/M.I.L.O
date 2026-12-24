"""The vault key is tied to the Windows account, can be recovered, and is never replaced by accident.

Synthetic keys and data in temporary folders. Another Windows account is simulated by making Windows
refuse to decrypt; no second account is used.
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import pywintypes
import win32crypt
from cryptography.fernet import Fernet
from PyQt5.QtWidgets import QInputDialog, QMessageBox

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

import backup  # noqa: E402
import gui.main_window as main_window  # noqa: E402
from core import security  # noqa: E402
from database.database import Database  # noqa: E402

PASSPHRASE = "a synthetic passphrase"


@pytest.fixture(autouse=True)
def folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # data/ is relative to the working directory
    monkeypatch.delenv("VAULT_MASTER_KEY", raising=False)
    monkeypatch.setattr(security, "_load_env_file", lambda base_dir: None)
    monkeypatch.setattr(security, "KEY_FILE", str(tmp_path / "assets" / ".vault_key"))
    monkeypatch.setattr(security, "SCRYPT_N", 2**10)  # fast key derivation for tests
    monkeypatch.setattr(backup, "ROOT", tmp_path)
    (tmp_path / "assets").mkdir()
    return tmp_path


@pytest.fixture
def other_account(monkeypatch):
    """Call it to continue as another Windows account, which can only open what it locked itself."""
    real_lock, real_open, own = win32crypt.CryptProtectData, win32crypt.CryptUnprotectData, []

    def switch():
        monkeypatch.setattr(win32crypt, "CryptProtectData", lambda *a: own.append(real_lock(*a)) or own[-1])

        def unlock(blob, *rest):
            if blob not in own:
                raise pywintypes.error(-2146893813, "CryptUnprotectData", "Key not valid for use in specified state.")
            return real_open(blob, *rest)

        monkeypatch.setattr(win32crypt, "CryptUnprotectData", unlock)

    return switch


def key_path():
    return Path(security.KEY_FILE)


def old_installation():
    """Data and a readable key file, as versions before A5 left them."""
    key = Fernet.generate_key()
    key_path().write_bytes(key)
    db = Database()
    db.add_transaction("income", "salary", 2500.75)
    db.close()
    return key


def balance():
    db = Database()
    try:
        return db.get_balance()
    finally:
        db.close()


def readable_key_in(folder, key):
    return [p.name for p in Path(folder).rglob("*") if p.is_file() and key in p.read_bytes()]


# The window


class User:
    """Answers the password prompts and remembers the messages."""

    def __init__(self, monkeypatch):
        self.answers, self.said, self.asked = [], [], []
        monkeypatch.setattr(QInputDialog, "getText", self._ask)
        for box in ("information", "warning", "critical"):
            monkeypatch.setattr(QMessageBox, box, lambda *args, **kwargs: self.said.append(args[2]))

    def _ask(self, parent, title, label, *args):
        self.asked.append(label)
        answer = self.answers.pop(0)
        return answer or "", answer is not None


@pytest.fixture
def start(qtbot, monkeypatch, folder):
    """Open the real window with real PIN and key files. Speech, voice, webcam and the assistant are replaced."""
    user = User(monkeypatch)
    pins = security.PinManager(str(folder / "assets" / ".pin_hash"), str(folder / "assets" / ".pin_salt"))
    monkeypatch.setattr(main_window, "PinManager", lambda: pins)
    user.photos = []
    monkeypatch.setattr(main_window, "capture_intruder", lambda: user.photos.append(1))
    monkeypatch.setattr(main_window, "TextToSpeech", lambda *a, **k: MagicMock())
    monkeypatch.setattr(main_window, "VoiceRecognizer", lambda *a, **k: MagicMock())
    monkeypatch.setattr(main_window, "MILOAssistant", lambda *a, **k: MagicMock())
    monkeypatch.setattr(main_window.MainWindow, "setup_ui", _nothing)
    monkeypatch.setattr(main_window.MainWindow, "refresh_all", _nothing)
    monkeypatch.setattr(main_window.MainWindow, "prompt_voice_enrollment_if_needed", _nothing)

    def open_window(*answers):
        user.answers[:] = answers
        user.said.clear()
        user.asked.clear()
        window = main_window.MainWindow()
        qtbot.addWidget(window)
        opened = window.authenticated
        if opened:
            window.close()
        assert user.answers == [], "not every answer was asked for"
        return opened

    return open_window, user, pins


def _nothing(self):
    """A module function, because a start-up timer still calls it after the test has ended."""


def test_new_installation_gets_a_locked_key_and_a_recovery_copy(start):
    open_window, _, _ = start
    assert open_window("1357", "1357", "short", PASSPHRASE, "a different one", PASSPHRASE, PASSPHRASE)
    key = security.load_key()
    assert readable_key_in(".", key) == []
    assert security.read_recovery(PASSPHRASE) == key
    assert open_window("1357")  # nothing more is asked


def test_old_key_is_locked_after_the_recovery_copy_exists(start):
    open_window, _, pins = start
    key = old_installation()
    pins.set_pin("1357")
    assert open_window("1357", PASSPHRASE, PASSPHRASE)
    assert readable_key_in(".", key) == [] and security.load_key() == key
    assert security.read_recovery(PASSPHRASE) == key
    assert balance() == 2500.75


def test_old_key_stays_as_it_is_when_the_user_declines(start):
    open_window, user, pins = start
    key = old_installation()
    pins.set_pin("1357")
    for _ in range(2):  # it asks again at the next start
        assert open_window("1357", None)
        assert key_path().read_bytes() == key and "copies" in user.said[-1]
    assert balance() == 2500.75


@pytest.mark.parametrize("step", ["recovery", "lock", "read back"])
def test_a_failure_while_locking_keeps_the_old_key(start, monkeypatch, step):
    open_window, user, pins = start
    key = old_installation()
    pins.set_pin("1357")
    if step == "recovery":
        monkeypatch.setattr(security, "write_recovery", MagicMock(side_effect=OSError("disk full")))
    elif step == "lock":
        monkeypatch.setattr(win32crypt, "CryptProtectData", MagicMock(side_effect=pywintypes.error(1, "x", "y")))
    else:
        monkeypatch.setattr(win32crypt, "CryptUnprotectData", lambda *a: ("", b"something else"))
    assert open_window("1357", PASSPHRASE, PASSPHRASE)
    assert key_path().read_bytes() == key and "not" in user.said[-1]


def test_interrupted_locking_is_finished_at_the_next_start(start):
    open_window, _, pins = start
    key = old_installation()
    pins.set_pin("1357")
    security.write_recovery(PASSPHRASE, key)
    assert open_window("1357")
    assert readable_key_in(".", key) == [] and balance() == 2500.75


def test_folder_on_another_account_needs_the_recovery_passphrase(start, other_account):
    open_window, user, pins = start
    old_installation()
    pins.set_pin("1357")
    assert open_window("1357", PASSPHRASE, PASSPHRASE)
    before = key_path().read_bytes()

    other_account()
    with pytest.raises(security.KeyUnreadable):
        Database()
    assert not open_window("1357", "a wrong passphrase", None)
    assert key_path().read_bytes() == before
    assert open_window("1357", PASSPHRASE)
    assert balance() == 2500.75
    assert open_window("1357")  # it now belongs to this account


@pytest.mark.parametrize("content", [None, b"", b"damaged", b"MILOKEY1damaged"])
def test_lost_or_damaged_key_is_recovered_and_never_replaced(start, content):
    open_window, user, pins = start
    key = old_installation()
    pins.set_pin("1357")
    recovery = Path(security.recovery_file())

    def damage():
        key_path().unlink(missing_ok=True)
        if content is not None:
            key_path().write_bytes(content)

    damage()
    assert not open_window("1357")  # no recovery copy
    assert "backup" in user.said[-1]
    assert (key_path().read_bytes() if content is not None else None) == content
    security.write_recovery(PASSPHRASE, key)
    assert recovery.exists() and open_window("1357", PASSPHRASE)
    assert balance() == 2500.75


def test_recovery_copy_of_another_key_is_not_trusted(start):
    open_window, _, pins = start
    key = old_installation()
    pins.set_pin("1357")
    security.write_recovery("someone else's passphrase", Fernet.generate_key())
    assert open_window("1357", PASSPHRASE, PASSPHRASE)  # asks for a new one instead of locking the key
    assert security.read_recovery(PASSPHRASE) == key and balance() == 2500.75


def test_readable_key_file_is_locked_even_if_the_environment_has_the_key(start, monkeypatch):
    open_window, _, pins = start
    key = old_installation()
    pins.set_pin("1357")
    monkeypatch.setenv("VAULT_MASTER_KEY", key.decode())
    assert open_window("1357", PASSPHRASE, PASSPHRASE)
    assert readable_key_in(".", key) == []
    assert security.read_key_file(key_path()) == key


# PIN


@pytest.mark.parametrize("content", [b"", b"damaged"])
def test_damaged_pin_file_is_treated_like_a_deleted_one(start, content):
    open_window, _, pins = start
    key = old_installation()
    pins.set_pin("1357")
    security.write_recovery(PASSPHRASE, key)
    Path(pins.pin_file).write_bytes(content)
    assert open_window(PASSPHRASE, "8642", "8642")
    assert pins.verify_pin("8642")


def test_deleting_the_pin_file_does_not_allow_a_new_pin(start):
    open_window, user, pins = start
    old_installation()
    pins.set_pin("1357")
    Path(pins.pin_file).unlink()
    Path("data").rename("elsewhere")  # as if MILO was started from another folder
    assert not open_window()
    Path("elsewhere").rename("data")
    assert not open_window()  # no recovery copy either
    assert "backup" in user.said[-1] and not pins.has_pin()

    security.write_recovery("someone else's passphrase", Fernet.generate_key())
    assert not open_window("someone else's passphrase", None)

    security.write_recovery(PASSPHRASE, security.load_key())
    assert not open_window("a wrong passphrase", None)
    assert open_window(PASSPHRASE, "8642", "8642")
    assert pins.verify_pin("8642") and balance() == 2500.75


def test_wrong_pins_are_remembered_after_a_restart(start, monkeypatch):
    open_window, user, pins = start
    now = [1_800_000_000.0]
    monkeypatch.setattr(security.time, "time", lambda: now[0])
    pins.set_pin("1357")
    security.write_key(Fernet.generate_key())
    security.write_recovery(PASSPHRASE, security.load_key())

    assert not open_window("1111", None)
    assert not open_window("1111", None)
    assert not open_window("1111") and user.photos == [1]  # the third wrong PIN, over three starts
    assert not open_window() and "5 minutes" in user.said[-1]  # not even asked
    assert user.photos == [1]
    now[0] += 301
    assert not open_window("1", "2", "3")
    now[0] += 301
    assert not open_window() and "5 minutes" in user.said[-1]  # the second wait is 10 minutes
    now[0] += 300
    assert open_window("1357")
    assert not open_window("1111", None)  # the count started again
    assert open_window("1357")


def test_pin_lock_counts_wrong_pins_in_a_row_and_refuses_the_right_one(folder):
    pins = security.PinManager(str(folder / "h"), str(folder / "s"))
    pins.set_pin("1357")
    assert not pins.verify_pin("1") and not pins.verify_pin("2")
    assert pins.verify_pin("1357") and pins.attempts_left() == 3
    assert [pins.verify_pin(pin) for pin in ("1", "2", "3")] == [False] * 3
    assert pins.seconds_locked() > 0 and not pins.verify_pin("1357")


def test_pin_file_from_before_a5_still_works(folder):
    pins = security.PinManager(str(folder / "h"), str(folder / "s"))
    pins.set_pin("1357")
    old_format = (folder / "h").read_bytes().split()[0]
    (folder / "h").write_bytes(old_format)
    assert pins.verify_pin("1357") and not pins.verify_pin("1111") and pins.verify_pin("1357")
    (folder / "h").write_bytes(b"damaged")
    assert not pins.verify_pin("1357")


def test_database_refuses_a_key_that_does_not_fit(folder):
    old_installation()
    key_path().write_bytes(Fernet.generate_key())
    with pytest.raises(security.KeyUnreadable, match="does not open"):
        Database()


# Backup


def places():
    return Path("data/milo.db").resolve(), key_path()


def test_restore_on_another_account_can_be_opened_there(start, other_account, folder):
    open_window, _, pins = start
    key = old_installation()
    security.write_key(key)
    saved = backup.create(*places(), PASSPHRASE, folder / "usb")
    other_account()
    for path in [*Path("data").iterdir(), *Path("assets").iterdir()]:
        path.unlink()
    backup.restore(saved, PASSPHRASE, *places())
    assert readable_key_in(".", key) == [] and balance() == 2500.75
    assert open_window(PASSPHRASE, "1357", "1357")  # a new PIN needs the backup's passphrase


def test_restore_key_keeps_newer_data(other_account, folder, monkeypatch):
    key = old_installation()
    security.write_key(key)
    saved = backup.create(*places(), PASSPHRASE, folder / "usb")
    db = Database()
    db.add_transaction("income", "newer", 100)
    db.close()
    other_account()
    with pytest.raises(backup.BackupError, match="Windows account"):
        backup.create(*places(), PASSPHRASE, folder / "usb")
    monkeypatch.setattr(sys, "argv", ["backup.py", "restore-key", str(saved)])
    monkeypatch.setattr(backup.getpass, "getpass", lambda prompt: PASSPHRASE)
    assert backup.main() == 0
    assert balance() == 2600.75 and security.read_recovery(PASSPHRASE) == key


def test_restore_key_refuses_a_backup_with_another_key(folder):
    old_installation()
    saved = backup.create(*places(), PASSPHRASE, folder / "usb")
    for path in Path("data").iterdir():
        path.unlink()
    key = old_installation()
    with pytest.raises(backup.BackupError, match="another key"):
        backup.restore_key(saved, PASSPHRASE, *places())
    assert key_path().read_bytes() == key and not Path(security.recovery_file()).exists()
