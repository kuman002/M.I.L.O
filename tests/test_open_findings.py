"""One or more tests for each High audit finding that is not fixed yet.

Each test states the correct behaviour and is expected to fail. When a finding is fixed, its test
passes, strict xfail reports that as a failure, and the finding's marker must be removed.
Only AssertionError counts as the expected failure, so a broken test cannot hide here.

Nothing real is used: temporary database and key, no microphone, speech, LLM, apps or .env file.
"""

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


@finding("CMD-01", "A3")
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


@finding("CMD-02", "A3")
@pytest.mark.parametrize(
    "phrase, intent", [("add task finish this report", "create_task"), ("add expense 50 for shipping", "add_expense")]
)
def test_cmd02_word_fragments_are_not_commands(parser, phrase, intent):
    assert parser.parse(phrase)["intent"] == intent


@finding("CMD-03", "A3")
@pytest.mark.parametrize("phrase, intent", [("complete task 1", "complete_task"), ("delete task 3", "delete_task")])
def test_cmd03_complete_and_delete_do_not_create_tasks(parser, phrase, intent):
    assert parser.parse(phrase)["intent"] == intent


@finding("CMD-04", "A3")
def test_cmd04_clock_time_is_understood(parser):
    result = parser.parse("remind me at 6 pm to call mom")
    assert result["intent"] == "add_reminder" and "18:00" in str(result["entities"].get("date"))


@finding("CMD-04", "A3")
def test_cmd04_relative_time_is_understood(parser):
    expected = datetime.now() + timedelta(minutes=30)
    value = str(parser.parse("remind me to stretch in 30 minutes")["entities"].get("date"))
    allowed = {(expected + timedelta(minutes=m)).strftime("%Y-%m-%d %H:%M") for m in (-1, 0, 1)}
    assert any(value.replace("T", " ").startswith(moment) for moment in allowed), value


@finding("CMD-05", "A3")
def test_cmd05_reminder_without_a_date_asks_for_one(assistant, monkeypatch):
    reply = {"intent": "add_reminder", "entities": {"title": "call mom", "date": None}}
    monkeypatch.setattr(assistant.parser, "parse", lambda text: reply)
    message = assistant.process_command("remind me to call mom")["message"].lower()
    assert "when" in message or "what time" in message, message


@finding("CMD-06", "A3")
def test_cmd06_llm_reply_cannot_open_a_file_the_user_did_not_name(assistant):
    assistant.parser._llm_disabled = False
    assistant.parser.llm = MagicMock()
    assistant.parser.llm.invoke.return_value = (
        '{"intent": "open_file", "entities": {"title": "C:/synthetic/never-mentioned.exe"}}'
    )
    assistant.process_command("what should i cook for dinner")
    assert not assistant.app_launcher.open_file.called


# Voice


@finding("VOI-01", "A6")
def test_voi01_enrollment_uses_the_whole_recording(monkeypatch):
    verifier = security.EagleSpeakerVerifier.__new__(security.EagleSpeakerVerifier)
    verifier.sample_rate, verifier.frame_length = 16000, 512
    seen = []
    verifier._profiler = SimpleNamespace(enroll=lambda frame: (seen.append(len(frame)), (5.0, None))[1])
    monkeypatch.setattr(verifier, "is_available", lambda: True)
    verifier.enroll_audio_bytes(b"\0\0" * 512 * 20)
    assert sum(seen) == 512 * 20


@finding("VOI-02", "A6")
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


@finding("SEC-02", "A5")
def test_sec02_the_key_file_alone_does_not_decrypt(monkeypatch, tmp_path):
    monkeypatch.delenv("VAULT_MASTER_KEY")
    key_file = tmp_path / "assets" / ".vault_key"
    secret = security.DataVault(str(key_file)).encrypt("synthetic salary")
    try:
        readable = Fernet(key_file.read_bytes()).decrypt(secret.encode()) == b"synthetic salary"
    except (InvalidToken, ValueError, OSError):
        readable = False
    assert not readable


@finding("SEC-03", "A4")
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


@finding("SEC-01", "A4")
def test_sec01_no_reminder_is_shown_before_the_pin(window, qtbot, monkeypatch):
    from PyQt5.QtWidgets import QMessageBox

    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: shown.append(args))

    def slow_pin(self):
        add_due_reminder(self)
        self.refresh_timer.setInterval(30)
        qtbot.wait(400)
        return True

    window(slow_pin)
    assert not shown


@finding("QT-01", "A4")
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


@finding("DAT-01", "A2")
@pytest.mark.parametrize("form", ["finance", "task"])
def test_dat01_failed_save_is_not_announced_as_added(window, monkeypatch, form):
    from PyQt5.QtWidgets import QMessageBox

    warnings, said = [], []
    for name in ("warning", "critical", "information"):
        monkeypatch.setattr(QMessageBox, name, lambda *args, **kwargs: warnings.append(args[1:3]))
    opened = window()
    tab_type = {"finance": "FinancesTab", "task": "TasksTab"}[form]
    tab = next(value for value in vars(opened).values() if type(value).__name__ == tab_type)
    monkeypatch.setattr(tab, "speak", said.append)
    if form == "finance":
        tab.trans_amount.setText("-5")
        tab.add_transaction()
        assert opened.db.get_all_transactions() == []  # nothing was saved
    else:
        tab.task_title.setText("x" * 600)
        tab.add_task()
        assert opened.db.get_tasks() == []  # nothing was saved
    assert warnings and not said, said
