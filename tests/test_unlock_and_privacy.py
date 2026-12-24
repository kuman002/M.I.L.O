"""Nothing is loaded before the PIN, finance data has no readable copy, and alerts do not stack.

Nothing real is used: temporary database, key and PIN files, no microphone, speech, webcam, LLM or apps.
"""

import sqlite3
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from cryptography.fernet import Fernet
from PyQt5.QtWidgets import QInputDialog, QMessageBox

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import gui.main_window as main_window  # noqa: E402
from core import security  # noqa: E402
from database import database as database_module  # noqa: E402
from database.database import Database  # noqa: E402
from managers.finance_manager import FinanceManager  # noqa: E402
from nlp.nlp_parser import NLPParser  # noqa: E402


def _nothing(self):
    """A module function, because a start-up timer still calls it after the test has ended."""


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # data/ is relative to the working directory
    monkeypatch.setattr(security, "_load_env_file", lambda base_dir: None)
    monkeypatch.setenv("VAULT_MASTER_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(security, "KEY_FILE", str(tmp_path / "assets" / ".vault_key"))
    monkeypatch.setattr(security, "SCRYPT_N", 2**10)  # fast key derivation for tests
    (tmp_path / "assets").mkdir()
    monkeypatch.setattr(NLPParser, "_init_llm", lambda self: setattr(self, "llm", None))


# PIN first


@pytest.fixture
def start(qtbot, monkeypatch, tmp_path):
    """Open the real window with the real PIN check. Return the window, what was loaded and the photos taken."""
    loaded, photos = [], []
    pins = security.PinManager(str(tmp_path / "pin" / "hash"), str(tmp_path / "pin" / "salt"))
    monkeypatch.setattr(main_window, "PinManager", lambda: pins)
    monkeypatch.setattr(main_window, "capture_intruder", lambda: photos.append(1))
    for name in ("Database", "TextToSpeech", "MILOAssistant", "VoiceRecognizer"):
        real = getattr(main_window, name)
        make = real if name in ("Database", "MILOAssistant") else lambda *a, **k: MagicMock()
        monkeypatch.setattr(
            main_window, name, lambda *a, _name=name, _make=make, **k: (loaded.append(_name), _make(*a, **k))[1]
        )
    monkeypatch.setattr(main_window.MainWindow, "prompt_voice_enrollment_if_needed", _nothing)
    for box in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, box, lambda *a, **k: None)

    def open_window(answers, saved_pin="2468"):
        if saved_pin:
            pins.set_pin(saved_pin)
            security.write_recovery("a synthetic passphrase", security.load_key())
        answers = iter(answers)

        def ask(*args, **kwargs):
            assert loaded == [] and not Path("data").exists(), "loaded before the PIN"
            answer = next(answers)
            return answer or "", answer is not None

        monkeypatch.setattr(QInputDialog, "getText", ask)
        opened = main_window.MainWindow()
        qtbot.addWidget(opened)
        if opened.authenticated:
            opened.refresh_timer.stop()
        return opened, loaded, photos

    return open_window


@pytest.mark.parametrize("answers", [["2468"], ["1111", "2468"], ["1111", "", "2468"]])
def test_data_is_loaded_only_after_the_right_pin(start, answers):
    opened, loaded, photos = start(answers)
    assert opened.authenticated and opened.isVisible()
    assert loaded == ["Database", "TextToSpeech", "MILOAssistant", "VoiceRecognizer"]
    assert opened.tabs.count() == 5 and not photos


def test_first_start_sets_a_pin_before_loading(start):
    opened, loaded, _ = start(["12", "1357", "9999", "1357", "1357", None], saved_pin=None)
    assert opened.authenticated and "Database" in loaded
    assert opened.pin_manager.verify_pin("1357")


@pytest.mark.parametrize(
    "answers, saved_pin, photo_count",
    [([None], "2468", 0), (["1111", None], "2468", 0), (["1111", "2222", "3333"], "2468", 1), ([None], None, 0),
     (["1357", None], None, 0)],
)
def test_without_the_pin_nothing_is_loaded_and_the_window_closes(start, answers, saved_pin, photo_count):
    opened, loaded, photos = start(answers, saved_pin)
    assert not opened.authenticated and not opened.isVisible()
    assert loaded == [] and not Path("data").exists()
    assert len(photos) == photo_count


# No readable copy of finance data


def files_containing(folder, *words):
    return [
        (path.name, word) for path in Path(folder).rglob("*") if path.is_file()
        for word in words if word.encode() in path.read_bytes()
    ]


def test_new_finance_records_leave_nothing_readable_on_disk(tmp_path):
    db = Database(str(tmp_path / "db" / "milo.db"))
    finances = FinanceManager(db)
    assert finances.add_expense("synthetic-food", 4321.75, "synthetic-note")["success"]
    assert finances.add_income("synthetic-pay", 8765.25)["success"]
    words = ("synthetic-food", "synthetic-note", "synthetic-pay", "4321.75", "8765.25")
    assert files_containing(tmp_path / "db", *words) == []  # also the -wal file, while MILO is open
    db.close()
    assert files_containing(tmp_path / "db", *words) == []


@pytest.fixture
def old_database(tmp_path):
    """A version 1 database that still has readable copies, some of them in deleted rows."""
    path = tmp_path / "db" / "milo.db"
    db = Database(str(path))
    db.add_transaction("expense", "synthetic-food", 4321.75)
    db.add_task("keep this task")
    with db.conn as conn:
        for number in range(200):
            conn.execute(
                "INSERT INTO user_activity (activity_type, activity_data) VALUES (?, ?)",
                (("expense_added", "income_added")[number % 2], f"synthetic-food: 4321.75 {number}"),
            )
        conn.execute("INSERT INTO user_activity (activity_type, activity_data) VALUES ('task_created', 'Task: kept')")
        conn.execute("DELETE FROM user_activity WHERE id > 100 AND activity_type != 'task_created'")
        conn.execute("PRAGMA user_version = 1")
    db.close()
    assert files_containing(path.parent, "synthetic-food")
    return path


def test_old_readable_copies_are_removed_from_the_file(old_database):
    db = Database(str(old_database))
    assert files_containing(old_database.parent, "synthetic-food", "4321.75") == []
    # Nothing else is lost.
    assert [(t["category"], t["amount"]) for t in db.get_all_transactions()] == [("synthetic-food", 4321.75)]
    assert [t["title"] for t in db.get_tasks()] == ["keep this task"]
    assert db.conn.execute("SELECT count(*) FROM user_activity").fetchone()[0] == 101
    assert db.get_activity_patterns("task_created")[0]["activity_data"] == "Task: kept"
    assert db.conn.execute("PRAGMA user_version").fetchone()[0] == database_module.SCHEMA_VERSION
    assert db.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    db.close()


def test_cleaning_is_tried_again_when_another_program_blocks_it(old_database):
    reader = sqlite3.connect(old_database)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM user_activity").fetchone()
    blocked = Database(str(old_database))  # it still starts
    assert blocked.conn.execute("PRAGMA user_version").fetchone()[0] == 1
    assert blocked.get_all_transactions()[0]["amount"] == 4321.75
    blocked.close()
    reader.close()

    Database(str(old_database)).close()
    assert files_containing(old_database.parent, "synthetic-food", "4321.75") == []


def test_cleaning_runs_once(old_database):
    Database(str(old_database)).close()
    changed = old_database.stat().st_mtime_ns
    statements = []
    db = Database.__new__(Database)
    real_connect = sqlite3.connect

    def connect(*args, **kwargs):
        conn = real_connect(*args, **kwargs)
        conn.set_trace_callback(statements.append)
        return conn

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(database_module.sqlite3, "connect", connect)
        db.__init__(str(old_database))
    db.close()
    assert changed and statements and not any("VACUUM" in s for s in statements)


# One popup


@pytest.fixture
def alerts(start, qtbot, monkeypatch):
    """The unlocked window, with popups that stay open while the refresh timer keeps running."""
    opened, _, _ = start(["2468"])
    popups, still_open, stacked = [], [], []

    def popup(parent, title, text, *args):
        popups.append(text)
        stacked.extend((below, text) for below in still_open)
        still_open.append(text)
        if len(popups) < 4:
            qtbot.wait(150)
        still_open.pop()

    monkeypatch.setattr(QMessageBox, "information", popup)
    yield opened, popups
    assert stacked == []


def add_reminder(opened, message, when="2020-01-01 00:00"):
    with opened.db.conn as conn:
        conn.execute("INSERT INTO reminders (message, datetime, status) VALUES (?, ?, 'pending')", (message, when))


def run_with_timer(opened):
    opened.refresh_timer.start(30)
    opened.refresh_all()
    opened.refresh_timer.stop()


def test_each_reminder_is_shown_and_spoken_once(alerts):
    opened, popups = alerts
    add_reminder(opened, "first")
    add_reminder(opened, "second", "2020-01-02 00:00")
    run_with_timer(opened)
    assert ["first" in popups[0], "second" in popups[1], len(popups)] == [True, True, 2]
    assert opened.tts.speak.call_count == 2
    assert {row["status"] for row in opened.db.conn.execute("SELECT status FROM reminders")} == {"completed"}


def test_habit_alert_waits_until_the_reminder_is_closed(alerts, monkeypatch):
    opened, popups = alerts
    add_reminder(opened, "first")
    habits = opened.assistant.habit_manager
    monkeypatch.setattr(habits, "get_habits", lambda: [{"id": 1, "name": "walk", "reminder_time": "00:00"}])
    run_with_timer(opened)
    assert len(popups) == 2 and "first" in popups[0] and "walk" in popups[1]  # shown later, not lost
    assert habits.get_due_habit_reminders() == []


def test_a_failed_popup_does_not_block_later_ones(alerts, monkeypatch):
    opened, popups = alerts
    add_reminder(opened, "first")
    monkeypatch.setattr(QMessageBox, "information", MagicMock(side_effect=RuntimeError))
    opened.check_reminders()
    assert opened.db.conn.execute("SELECT status FROM reminders").fetchone()[0] == "pending"  # not lost
    monkeypatch.setattr(QMessageBox, "information", lambda *args: popups.append(args[2]))
    opened.check_reminders()
    assert len(popups) == 1
