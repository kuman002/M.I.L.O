"""One or more tests for each High audit finding. All are fixed since phase A6.

Mark the test of a new, unfixed finding with @finding(name, phase). It then states
the correct behaviour and is expected to fail. When the finding is fixed, its test passes, strict xfail reports that as a failure, and the finding's marker must be removed.
The test stays as a normal test.
Only AssertionError counts as the expected failure, so a broken test cannot hide here.

Nothing real is used: temporary database and key, no microphone, speech, LLM, apps or .env file.
"""

import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from cryptography.fernet import Fernet, InvalidToken

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from core import security  # noqa: E402
from database.database import Database  # noqa: E402
from nlp.nlp_parser import NLPParser  # noqa: E402


def finding(name, phase):
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason=f"{name}, planned for {phase}")


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # data/ is relative to the working directory
    monkeypatch.setattr(security, "_load_env_file", lambda base_dir: None)
    monkeypatch.setenv("VAULT_MASTER_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(NLPParser, "_init_llm", lambda self: setattr(self, "llm", None))


@pytest.fixture
def parser():
    return NLPParser()


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "test.db"))
    yield database
    database.close()


@pytest.fixture
def assistant(db, monkeypatch):
    import assistant as module

    launcher = MagicMock()
    launcher.open_file.return_value = {"success": True, "message": "opened"}
    monkeypatch.setattr(module, "AppLauncher", lambda *args, **kwargs: launcher)
    return module.MILOAssistant(db, tts=MagicMock())


# Commands


@pytest.mark.parametrize(
    "phrase, amount",
    [
        ("spent 12.50 on lunch", 12.5),
        ("spent 1,500 rupees on rent", 1500),
        ("spent twenty five rupees on tea", 25),
    ],
)
def test_cmd01_amounts_are_exact(parser, phrase, amount):
    assert parser.parse(phrase)["entities"].get("amount") == amount


@pytest.mark.parametrize(
    "phrase, intent", [("add task finish this report", "create_task"), ("add expense 50 for shipping", "add_expense")]
)
def test_cmd02_word_fragments_are_not_commands(parser, phrase, intent):
    assert parser.parse(phrase)["intent"] == intent


@pytest.mark.parametrize("phrase, intent", [("complete task 1", "complete_task"), ("delete task 3", "delete_task")])
def test_cmd03_complete_and_delete_do_not_create_tasks(parser, phrase, intent):
    assert parser.parse(phrase)["intent"] == intent


def test_cmd04_clock_time_is_understood(parser):
    result = parser.parse("remind me at 6 pm to call mom")
    assert result["intent"] == "add_reminder" and "18:00" in str(result["entities"].get("date"))


def test_cmd04_relative_time_is_understood(parser):
    expected = datetime.now() + timedelta(minutes=30)
    value = str(parser.parse("remind me to stretch in 30 minutes")["entities"].get("date"))
    allowed = {(expected + timedelta(minutes=m)).strftime("%Y-%m-%d %H:%M") for m in (-1, 0, 1)}
    assert any(value.replace("T", " ").startswith(moment) for moment in allowed), value


def test_cmd05_reminder_without_a_date_asks_for_one(assistant, monkeypatch):
    reply = {"intent": "add_reminder", "entities": {"title": "call mom", "date": None}}
    monkeypatch.setattr(assistant.parser, "parse", lambda text: reply)
    message = assistant.process_command("remind me to call mom")["message"].lower()
    assert "when" in message or "what time" in message, message


def test_cmd06_llm_reply_cannot_open_a_file_the_user_did_not_name(assistant):
    assistant.parser._llm_disabled = False
    assistant.parser.llm = MagicMock()
    assistant.parser.llm.invoke.return_value = (
        '{"intent": "open_file", "entities": {"title": "C:/synthetic/never-mentioned.exe"}}'
    )
    assistant.process_command("what should i cook for dinner")
    assert not assistant.app_launcher.open_file.called


# Voice


def test_voi01_enrollment_uses_the_whole_recording(monkeypatch):
    verifier = security.EagleSpeakerVerifier.__new__(security.EagleSpeakerVerifier)
    verifier.sample_rate, verifier.frame_length = 16000, 512
    seen = []
    verifier._profiler = SimpleNamespace(enroll=lambda frame: (seen.append(len(frame)), (5.0, None))[1])
    monkeypatch.setattr(verifier, "is_available", lambda: True)
    verifier.enroll_audio_bytes(b"\0\0" * 512 * 20)
    assert sum(seen) == 512 * 20


@pytest.mark.parametrize("problem", ["unavailable", "no score", "error"])
def test_voi02_failed_speaker_check_rejects_when_a_profile_exists(problem):
    from voice.voice_recognition_optimized import VoiceRecognizer

    recognizer = VoiceRecognizer.__new__(VoiceRecognizer)
    recognizer.voice_biometrics = SimpleNamespace(
        has_profile=lambda: True,
        is_available=lambda: problem != "unavailable",
        sample_rate=16000,
        threshold=0.7,
        verify_audio_bytes=MagicMock(return_value=None, side_effect=RuntimeError if problem == "error" else None),
    )
    assert recognizer._verify_speaker(MagicMock()) is False


# Security


def test_sec02_the_key_file_alone_does_not_decrypt(monkeypatch, tmp_path):
    monkeypatch.delenv("VAULT_MASTER_KEY")
    key_file = tmp_path / "assets" / ".vault_key"
    secret = security.DataVault(str(key_file)).encrypt("synthetic salary")
    try:
        readable = Fernet(key_file.read_bytes()).decrypt(secret.encode()) == b"synthetic salary"
    except (InvalidToken, ValueError, OSError):
        readable = False
    assert not readable


def test_sec03_expenses_are_not_also_stored_in_plaintext(db):
    from managers.finance_manager import FinanceManager

    assert FinanceManager(db).add_expense("synthetic-category", 4321.75)["success"]
    dump = "\n".join(db.conn.iterdump())
    assert "synthetic-category" not in dump and "4321.75" not in dump


# Window


def _no_enrollment(self):
    """Module level on purpose: a timer calls it later and PyQt does not keep a replaced method alive."""


@pytest.fixture
def window(qtbot, monkeypatch, tmp_path):
    """Return a function that opens the real window with devices, speech and the PIN dialog replaced."""
    import gui.main_window as module

    recognizer = MagicMock()
    recognizer.is_available.return_value = False
    monkeypatch.setattr(module, "VoiceRecognizer", lambda *args, **kwargs: recognizer)
    monkeypatch.setattr(module, "TextToSpeech", lambda *args, **kwargs: MagicMock())
    monkeypatch.setattr(module.MainWindow, "prompt_voice_enrollment_if_needed", _no_enrollment)

    def open_window(pin=lambda self: True):
        monkeypatch.setattr(module.MainWindow, "_ensure_pin", pin)
        opened = module.MainWindow()
        qtbot.addWidget(opened)
        opened.refresh_timer.stop()
        return opened

    return open_window


def add_due_reminder(window):
    window.db.conn.execute(
        "CREATE TABLE IF NOT EXISTS reminders (id INTEGER PRIMARY KEY AUTOINCREMENT, message TEXT NOT NULL, "
        "datetime TEXT NOT NULL, status TEXT DEFAULT 'pending')"
    )
    window.db.conn.execute(
        "INSERT INTO reminders (message, datetime, status) VALUES ('synthetic', '2020-01-01 00:00', 'pending')"
    )
    window.db.conn.commit()


def test_sec01_no_reminder_is_shown_before_the_pin(window, qtbot, monkeypatch):
    from PyQt5.QtWidgets import QMessageBox

    earlier = Database()  # data/milo.db in the temporary folder, as an earlier run left it
    add_due_reminder(SimpleNamespace(db=earlier))
    earlier.close()
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: shown.append(args))

    def slow_pin(self):
        if hasattr(self, "refresh_timer"):
            self.refresh_timer.setInterval(30)
        qtbot.wait(400)
        assert not shown
        return True

    opened = window(slow_pin)
    opened.check_reminders()
    assert len(shown) == 1  # it was only waiting for the PIN


def test_qt01_one_reminder_opens_one_popup(window, qtbot, monkeypatch):
    from PyQt5.QtWidgets import QMessageBox

    opened = window()
    add_due_reminder(opened)
    popups = []

    def popup(*args, **kwargs):
        popups.append(args)
        if len(popups) < 3:
            qtbot.wait(150)  # the user has not clicked OK yet and the refresh timer keeps running

    monkeypatch.setattr(QMessageBox, "information", popup)
    opened.refresh_timer.start(30)
    opened.check_reminders()
    opened.refresh_timer.stop()
    assert len(popups) == 1


# Fixed in A2. These stay here as normal tests because they need the window above.


@pytest.fixture
def forms(window, monkeypatch):
    """The window, the message boxes it opened and what it said."""
    from PyQt5.QtWidgets import QMessageBox

    boxes, said = [], []
    for name in ("warning", "critical", "information"):
        monkeypatch.setattr(QMessageBox, name, lambda *args, **kwargs: boxes.append(args[1:3]))
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    opened = window()
    for tab in (opened.finances_tab, opened.tasks_tab, opened.habits_tab, opened.reminders_tab):
        monkeypatch.setattr(tab, "speak", said.append)
    return opened, boxes, said


@pytest.mark.parametrize("amount", ["-5", "nan", "inf", "abc", ""])
def test_dat01_refused_amount_is_shown_and_kept(forms, amount):
    opened, boxes, said = forms
    opened.finances_tab.trans_amount.setText(amount)
    opened.finances_tab.add_transaction()
    assert opened.db.get_all_transactions() == []
    assert len(boxes) == 1 and not said, said
    assert opened.finances_tab.trans_amount.text() == amount


def test_dat01_refused_task_is_shown_and_kept(forms):
    opened, boxes, said = forms
    opened.tasks_tab.task_title.setText("x" * 600)
    opened.tasks_tab.add_task()
    assert opened.db.get_tasks() == []
    assert len(boxes) == 1 and not said, said
    assert opened.tasks_tab.task_title.text() == "x" * 600


@pytest.mark.parametrize("form", ["finance", "task", "habit", "reminder"])
def test_dat01_database_error_is_shown_and_the_input_kept(forms, form):
    opened, boxes, said = forms
    tab, field, save, table = {
        "finance": (opened.finances_tab, "trans_amount", "add_transaction", "finances"),
        "task": (opened.tasks_tab, "task_title", "add_task", "tasks"),
        "habit": (opened.habits_tab, "habit_name", "add_habit", "habits"),
        "reminder": (opened.reminders_tab, "reminder_text", "add_reminder", "reminders"),
    }[form]
    opened.db.conn.execute(
        f"CREATE TRIGGER stop BEFORE INSERT ON {table} BEGIN SELECT RAISE(ABORT, 'synthetic error'); END"
    )
    getattr(tab, field).setText("12")
    getattr(tab, save)()
    assert len(boxes) == 1 and not said, said
    assert getattr(tab, field).text() == "12"

    opened.db.conn.execute("DROP TRIGGER stop")
    getattr(tab, save)()
    assert len(boxes) == 1 and len(said) == 1
    assert getattr(tab, field).text() == ""


def test_dat01_refused_task_edit_reopens_with_the_typed_title(forms, monkeypatch):
    from PyQt5.QtWidgets import QDialog, QLineEdit

    opened, boxes, said = forms
    manager = opened.assistant.task_manager
    manager.create_task("old title", priority="urgent")
    real_lookup, shown = manager.get_task_by_id, []

    def lookup(task_id):
        if len(shown) == 3:
            raise sqlite3.OperationalError("synthetic disk error")
        return real_lookup(task_id)

    monkeypatch.setattr(manager, "get_task_by_id", lookup)

    def user(dialog):
        title = dialog.findChild(QLineEdit)
        shown.append(title.text())
        title.setText(["", "   ", "new title", "new title"][len(shown) - 1])
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec_", user)
    opened.tasks_tab.edit_task(opened.db.get_tasks()[0])
    assert shown == ["old title", "", "   ", "new title"]
    assert len(boxes) == 3 and said == ["Task updated"]
    assert [(t["title"], t["priority"]) for t in opened.db.get_tasks()] == [("new title", "urgent")]


def test_dat01_deleting_a_task_that_is_gone_is_not_announced_as_deleted(forms):
    opened, boxes, said = forms
    opened.tasks_tab.delete_task({"id": 999, "title": "gone"})
    assert len(boxes) == 1 and not said
