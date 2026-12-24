"""Commands: amounts, whole words, times, deletes and LLM replies (CMD-01 to CMD-07).

Nothing real is used: temporary database and key, no microphone, speech, LLM, apps or .env file.
"""

import json
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import assistant as assistant_module  # noqa: E402
import gui.main_window as main_window  # noqa: E402
from core import security  # noqa: E402
from database.database import Database  # noqa: E402
from nlp import nlp_parser  # noqa: E402
from nlp.nlp_parser import NLPParser  # noqa: E402
from voice.voice_recognition_optimized import VoiceRecognizer  # noqa: E402

NOW = datetime(2026, 3, 4, 10, 0)  # a Wednesday


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(security, "_load_env_file", lambda base_dir: None)
    monkeypatch.setenv("VAULT_MASTER_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(NLPParser, "_init_llm", lambda self: setattr(self, "llm", None))
    monkeypatch.setattr(nlp_parser, "datetime", FixedClock)


@pytest.fixture
def parser():
    return NLPParser()


@pytest.fixture
def assistant(tmp_path, monkeypatch):
    database = Database(str(tmp_path / "test.db"))
    for service in ("AppLauncher", "RPAService", "GoogleService"):
        monkeypatch.setattr(assistant_module, service, lambda *a, **k: MagicMock())
    yield assistant_module.MILOAssistant(database, tts=MagicMock())
    database.close()


# --- CMD-01: amounts -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "phrase, amount",
    [
        ("spent 12.50 on lunch", 12.5),
        ("spent 1,500 rupees on rent", 1500),
        ("spent 1,50,000 on a bike", 150000),
        ("spent twenty five rupees on tea", 25),
        ("spent twenty-five rupees on tea", 25),
        ("spent one hundred and fifty on tea", 150),
        ("spent a hundred rupees on tea", 100),
        ("spent two point five dollars on tea", 2.5),
        ("spent 2k on shoes", 2000),
        ("spent one lakh on a bike", 100000),
        ("spent rs.500 on food", 500),
        ("spent \u20b9500 on food", 500),
        ("spent .50 on a pen", 0.5),
        ("buy 2 coffees 150 rupees", 150),
        ("spent 150 rupees on 2 coffees", 150),
        ("paid 500 for a taxi at 5 pm", 500),
        ("add expense 50 for shipping", 50),
        ("for food add a 50", 50),
        ("My wallet is crying, I just spent 45 dollars on an uber.", 45),
    ],
)
def test_amount_is_exact(parser, phrase, amount):
    result = parser.parse(phrase)
    assert (result["intent"], result["entities"].get("amount")) == ("add_expense", amount)


@pytest.mark.parametrize(
    "phrase",
    [
        "spent 50 on tea and 20 on bus",
        "bought 3 shirts for 1500",
        "spent one fifty on tea",
        "spent 12,50 on lunch",
        "spent 1.500 on lunch",
        "spent -50 on lunch",
        "spent 2 and a half on tea",
        "spent 5 rupees 50 paise on tea",
        "spent 50 rupees on tea and 200 for food",
        "add expense for food",
        "add expense hundred and twenty",
        "spent hundred and fifty rupees on tea",
        "spent hundred rupees on tea",
        "paid thousand five hundred rupees for rent",
        "spent a few hundred rupees on tea",
        "spent half a lakh on bike",
        "spent quarter of a thousand on food",
        "i bought an iphone 15",
        "i bought a samsung galaxy s 24",
        "spent 100 rupees each on 3 coffees",
        "spent 3 times 100 rupees on food",
        "spent minus 500 on food",
    ],
)
def test_unclear_amount_is_asked_about_and_not_saved(assistant, phrase):
    response = assistant.process_command(phrase)
    assert response["intent"] == "add_expense" and not response["success"]
    assert "amount" in response["message"].lower()
    assert assistant.finance_manager.get_summary()["total_expenses"] == 0


@pytest.mark.parametrize(
    "phrase, amount",
    [
        ("paid rent 5000", 5000),
        ("paid 15000 rent for january", 15000),
        ("paid the electricity bill 1200", 1200),
        ("spent on food 200", 200),
        ("add expense food 50", 50),
        ("i've spent 500 on food", 500),
        ("bought coffee for me and 2 friends for 300 rupees", 300),
    ],
)
def test_everyday_expense_is_saved_without_a_question(parser, phrase, amount):
    result = parser.parse(phrase)
    assert result["intent"] == "add_expense"
    assert result["entities"].get("amount") == amount
    assert "clarification_prompt" not in result["entities"]


@pytest.mark.parametrize(
    "phrase",
    [
        "salary credited 5000 rupees",
        "i got 500 rupees refund",
        "i didn't spend 500 on food",
        "i have not paid 500 for food",
        "show expenses above 500 rupees",
        "my friend paid 500 for me",
        "he spent 500 rupees on food",
        "send 500 rupees to mom",
        "the movie costs 500 rupees",
        "my rent is 12000 rupees",
        "rent is 12000 rupees",
        "rent is twelve thousand rupees",
        "i want to buy shoes for 500 rupees",
        "john owes me 500 rupees for food",
    ],
)
def test_money_the_user_did_not_spend_is_not_saved(assistant, phrase):
    assistant.process_command(phrase)
    assert assistant.finance_manager.get_transactions() == []


@pytest.mark.parametrize("phrase", ["spent 500 on petrol yesterday", "spent 200 last tuesday on food"])
def test_expense_from_another_day_says_which_date_was_used(assistant, phrase):
    response = assistant.process_command(phrase)
    assert response["success"]
    assert "today's date" in response["message"]
    assert "today's date" not in assistant.process_command("spent 50 on food")["message"]


def test_income_is_saved_as_income(assistant):
    assert assistant.process_command("add income 2500")["success"]
    assert assistant.process_command("i got paid 1,000")["success"]
    assert assistant.finance_manager.get_balance() == 3500


# --- CMD-02 and CMD-03: whole words, and the right action ------------------------------------


@pytest.mark.parametrize(
    "phrase, intent",
    [
        ("add task finish this report", "create_task"),
        ("add task check my balance", "create_task"),
        ("add task prepare the next slide", "create_task"),
        ("remind me in 2 hours to call mom", "add_reminder"),
        ("remind me tomorrow at 9 am to submit report", "add_reminder"),
        ("can you remind me at 6 pm to call mom", "add_reminder"),
        ("hey milo remind me at 6 pm to call mom", "add_reminder"),
        ("don't forget to remind me at 6 pm to call mom", "add_reminder"),
        ("call mom at 5 pm", "add_reminder"),
        ("check my balance", "check_balance"),
        ("what is my balance", "check_balance"),
        ("list tasks", "list_tasks"),
        ("show my tasks", "list_tasks"),
        ("hello milo", "greeting"),
        ("hi", "greeting"),
        ("Hey buddy, how is your day going?", "greeting"),
        ("help", "help"),
        ("next slide", "next_slide"),
        ("previous slide please", "prev_slide"),
        ("open chrome", "open_app"),
        ("open visual studio code", "open_app"),
        ("Fire up visual studio code for me, I need to work.", "open_app"),
        ("search for python tutorials", "computer_search"),
        ("google python tutorials", "google_search"),
        ("open browser and search cats", "google_search"),
        ("type hello world", "computer_type"),
        ("click the submit button", "computer_click_text"),
        ("don't open chrome", "unknown"),
        ("please do not delete task 3", "unknown"),
        ("dont spend 500 on shoes", "unknown"),
        ("did i spend 500 on shoes", "chitchat"),
        ("i need to research my thesis", "chitchat"),
        ("it is a multitasking day", "chitchat"),
        ("i spent 2 hours in traffic", "chitchat"),
        ("the next slide is ready", "chitchat"),
        ("the window is opening", "chitchat"),
        ("delete expense 3", "unknown"),
        ("complete task 1", "complete_task"),
        ("mark task 1 as done", "complete_task"),
        ("task 1 is done", "complete_task"),
        ("delete task three", "delete_task"),
        ("delete task buy milk", "delete_task"),
        ("remind me to delete task 3 at 6 pm", "add_reminder"),
    ],
)
def test_phrase_gets_the_right_action(parser, phrase, intent):
    assert parser.parse(phrase)["intent"] == intent


@pytest.mark.parametrize(
    "phrase, task_id",
    [
        ("complete task 1", 1),
        ("delete task three", 3),
        ("delete task #12", 12),
        ("delete task 3 and 4", None),
        ("delete task buy milk", None),
        ("delete task 3 tomorrow", None),
    ],
)
def test_task_number_is_exact_or_missing(parser, phrase, task_id):
    assert parser.parse(phrase)["entities"].get("task_id") == task_id


@pytest.mark.parametrize(
    "phrase, title",
    [
        ("add task finish this report", "finish this report"),
        ("add task to buy a gift for the boss", "buy a gift for the boss"),
        ("add task to create ui for tomorrow 4 pm", "create ui"),
        ("add task to kick the ball later", "kick the ball later"),
        ("add task call one of my friends", "call one of my friends"),
        ("remind me at 5pm to call mom", "call mom"),
        ("remind me to call mom at five pm", "call mom"),
        ("add task to create a dashboard", "create a dashboard"),
        ("add task plan the monday meeting", "plan the monday meeting"),
        ("add task prepare monday slides", "prepare monday slides"),
        ("add task prepare monday slides by 5 pm tomorrow", "prepare monday slides"),
        ("add task buy birthday cake at 6 pm", "buy birthday cake"),
        ("add task wed the couple at 6 pm", "wed the couple"),
        ("add task send the end of year report at 6 pm", "send the end of year report"),
    ],
)
def test_title_keeps_the_users_words(parser, phrase, title):
    assert parser.parse(phrase)["entities"]["title"] == title


# --- CMD-04 and CMD-05: times ----------------------------------------------------------------


@pytest.mark.parametrize(
    "when, expected",
    [
        ("at 5pm", "2026-03-04 17:00"),
        ("at 6 pm", "2026-03-04 18:00"),
        ("at 6 p.m.", "2026-03-04 18:00"),
        ("at five pm", "2026-03-04 17:00"),
        ("at 5.30 pm", "2026-03-04 17:30"),
        ("at 9 am", "2026-03-05 09:00"),
        ("at 12 am", "2026-03-05 00:00"),
        ("at 12 pm", "2026-03-04 12:00"),
        ("at noon", "2026-03-04 12:00"),
        ("at 18:30", "2026-03-04 18:30"),
        ("tomorrow 5 am", "2026-03-05 05:00"),
        ("tomorrow at 9 am", "2026-03-05 09:00"),
        ("tmr at 9 am", "2026-03-05 09:00"),
        ("at 6 pm march 4", "2026-03-04 18:00"),
        ("at 6 pm 5 march", "2026-03-05 18:00"),
        ("at 6 pm on 1 march", "2027-03-01 18:00"),
        ("2 days from now", "2026-03-06 10:00"),
        ("at about 7 pm", "2026-03-04 19:00"),
        ("sunday at 6 pm", "2026-03-08 18:00"),
        ("tomorow at 9 am", "2026-03-05 09:00"),
        ("tomorrow morning at 9", "2026-03-05 09:00"),
        ("tonight at 9", "2026-03-04 21:00"),
        ("at 5 in the evening", "2026-03-04 17:00"),
        ("day after tomorrow at 9 am", "2026-03-06 09:00"),
        ("on friday at 9 am", "2026-03-06 09:00"),
        ("next monday at 9 am", "2026-03-09 09:00"),
        ("on 2026-03-20 at 9 am", "2026-03-20 09:00"),
        ("on 5th june at 9 am", "2026-06-05 09:00"),
        ("in 30 minutes", "2026-03-04 10:30"),
        ("in 2 hours", "2026-03-04 12:00"),
        ("in an hour", "2026-03-04 11:00"),
        ("in half an hour", "2026-03-04 10:30"),
        ("in an hour and a half", "2026-03-04 11:30"),
        ("in 1 hour and 30 minutes", "2026-03-04 11:30"),
        ("in exactly one hour", "2026-03-04 11:00"),
        ("in 2 days at 9 am", "2026-03-06 09:00"),
    ],
)
def test_time_is_exact(parser, when, expected):
    for phrase in (f"remind me {when} to stretch", f"remind me to stretch {when}"):
        result = parser.parse(phrase)
        assert (result["intent"], result["entities"].get("date")) == ("add_reminder", f"{expected}:00"), phrase
        assert result["entities"]["title"] == "stretch"


@pytest.mark.parametrize(
    "when",
    [
        "",
        "at 5",
        "tomorrow",
        "tomorrow morning",
        "tomorrow 4",
        "tonight at 2",
        "next week",
        "later",
        "at 5 or 6 pm",
        "between 4 and 5 pm",
        "from 4 pm to 5 pm",
        "today at 9 am",
        "today and tomorrow at 9 am",
        "next friday at 9 am",
        "on wednesday at 9 pm",
        "on 5/6/2026 at 9 am",
        "on 30 february at 9 am",
        "at 13:75",
        "every day at 9 am",
        "10 minutes before lunch",
        "on the 5th at 9 am",
        "next week at 9 am",
        "at the weekend at 9 am",
        "yesterday at 9 am",
        "last friday at 9 am",
        "at quarter to 6 pm",
        "at half past 5 pm",
        "at half past 5",
        "10 minutes before 6 pm",
        "after 6 pm",
        "2 days before friday",
        "at 6 pm on fri",
        "on the first of january at 9 am",
        "on the last day of december at 9 am",
        "at 6 pm in january",
        "at 7 pm the night before the exam",
        "at 7 pm the evening after the party",
        "in an hour or so",
        "in a minute or two",
        "in a day or two",
        "at 6 pm in a week or so",
        "at 6 pm fri",
        "at 6 pm christmas",
        "on his birthday at 6 pm",
        "prepare monday slides by 5 pm",
        "at 6 pm on sun",
        "at 6 pm on christmas",
        "at 6 pm the following day",
        "a week from friday at 6 pm",
        "in 2 months at 6 pm",
        "in an hour and a quarter",
        "in 1 hour and 30",
        "at 17 30",
        "at half 5 pm",
        "at 6 pm london time",
        "at 5 pm on weekdays",
        "on mondays at 5 pm",
        "every single day at 5 pm",
        "in 999999999999 days",
    ],
)
def test_unclear_time_is_asked_about_and_not_saved(assistant, when):
    response = assistant.process_command(f"remind me to stretch {when}")
    assert response["intent"] == "add_reminder" and not response["success"], response
    assert "?" in response["message"] or "say it again" in response["message"].lower()
    assert saved_reminders(assistant) == []


def saved_reminders(assistant):
    with assistant.db.conn as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'reminders'").fetchone():
            return []
        return [tuple(row) for row in conn.execute("SELECT message, datetime FROM reminders")]


def test_reminder_is_saved_in_the_format_the_reminder_check_compares(assistant):
    response = assistant.process_command("remind me at 6 pm to call mom")
    assert response["success"] and "18:00" in response["message"]
    assert saved_reminders(assistant) == [("call mom", "2026-03-04 18:00")]


def test_task_with_a_day_keeps_the_day(assistant):
    assert assistant.process_command("add task pay rent tomorrow")["success"]
    task = assistant.task_manager.get_pending_tasks()[0]
    assert (task["title"], task["due_date"]) == ("pay rent", "2026-03-05")


# --- CMD-06: LLM replies ---------------------------------------------------------------------


def use_llm(parser, reply):
    parser.llm = MagicMock()
    parser.llm.invoke.return_value = reply if isinstance(reply, str) else json.dumps(reply)


@pytest.mark.parametrize("intent", ["open_file", "open_folder", "open_url", "computer_type", "computer_click_text",
                                    "delete_task", "setup_env", "read_emails", "made_up", ["open_file"], None])
def test_llm_cannot_choose_an_unlisted_action(assistant, intent):
    use_llm(assistant.parser, {"intent": intent, "entities": {"title": "C:/x.exe", "text": "x", "task_id": 1}})
    response = assistant.process_command("what should i cook for dinner")
    assert response["intent"] == "chitchat"


@pytest.mark.parametrize("reply", ["not json", "[]", "5", '{"intent": "create_task"}',
                                   '{"intent": "create_task", "entities": [1]}'])
def test_a_bad_llm_reply_affects_only_that_command(parser, reply):
    use_llm(parser, reply)
    assert parser.parse("what should i cook for dinner")["intent"] == "chitchat"
    use_llm(parser, {"intent": "create_task", "entities": {"title": "plan dinner"}})
    assert parser.parse("dinner needs planning")["entities"]["title"] == "plan dinner"


def test_llm_cannot_invent_amounts_dates_or_apps(parser):
    use_llm(parser, {"intent": "add_expense", "entities": {"amount": 900}})
    assert parser.parse("the shoes were expensive")["entities"].get("amount") is None
    assert parser.parse("would 500 be too much for shoes")["entities"].get("amount") is None
    use_llm(parser, {"intent": "add_reminder", "entities": {"title": "call mom", "date": "18:00:00"}})
    assert parser.parse("mom wants to hear from me")["entities"].get("date") is None
    use_llm(parser, {"intent": "open_app", "entities": {"app_name": "powershell"}})
    assert parser.parse("what should i cook for dinner")["intent"] == "chitchat"


def test_llm_is_not_asked_about_clear_commands(parser):
    use_llm(parser, {"intent": "create_task", "entities": {"title": "wrong"}})
    assert parser.parse("delete task 3")["intent"] == "delete_task"
    assert parser.parse("don't open chrome")["intent"] == "unknown"
    assert not parser.llm.invoke.called


# --- CMD-07: deleting the task the user means --------------------------------------------------


def test_list_shows_the_number_that_delete_and_complete_use(assistant):
    ids = {name: assistant.task_manager.create_task(name, priority=p)["task_id"]
           for name, p in (("low one", "low"), ("urgent one", "urgent"))}
    message = assistant.process_command("list tasks")["message"]
    for name, task_id in ids.items():
        assert f"{task_id}. {name}" in message


def test_delete_waits_for_a_yes_and_names_the_task(assistant):
    task_id = assistant.task_manager.create_task("buy milk")["task_id"]
    response = assistant.process_command(f"delete task {task_id}")
    assert "buy milk" in response["message"] and not response["success"]
    assert len(assistant.task_manager.get_pending_tasks()) == 1

    assert not assistant.confirm_delete(task_id, "another title")["success"]
    assert len(assistant.task_manager.get_pending_tasks()) == 1
    assert assistant.confirm_delete(task_id, "buy milk")["success"]
    assert assistant.task_manager.get_pending_tasks() == []


def test_deleting_an_unknown_task_says_so(assistant):
    response = assistant.process_command("delete task 99")
    assert "not found" in response["message"] and not response["data"]


# --- Voice router ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "phrase, command",
    [
        ("i need to research my thesis", None),
        ("we should go back home", None),
        ("we have to move forward with the plan", None),
        ("it is a multitasking day", None),
        ("my colleague spent the weekend in goa", None),
        ("the slide is nice", None),
        ("delete task 3", None),
        ("add task to buy milk", "ADD_TASK"),
        ("please add task to buy groceries", "ADD_TASK"),
        ("hey milo add task to buy milk", "ADD_TASK"),
        ("can you check balance for me", "CHECK_BALANCE"),
        ("remind me tomorrow at 9 am", "REMIND_ME"),
        ("next slide", "NEXT_SLIDE"),
        ("go back", "PREV_SLIDE"),
        ("go to the previous slide", "PREV_SLIDE"),
        ("hey milo are you there", "WAKE_WORD"),
        ("milo", "WAKE_WORD"),
        ("check balence", "CHECK_BALANCE"),
    ],
)
def test_voice_command_must_be_the_command_itself(phrase, command):
    recognizer = VoiceRecognizer.__new__(VoiceRecognizer)
    found = recognizer.detect_command(phrase)
    assert (found and found[0]) == command


# --- Questions and answers in the window ---------------------------------------------------------


def _nothing(self):
    """A module function, because a start-up timer still calls it after the test has ended."""


@pytest.fixture
def window(qtbot, monkeypatch, tmp_path):
    recognizer = VoiceRecognizer.__new__(VoiceRecognizer)
    voice = MagicMock()
    voice.detect_command.side_effect = recognizer.detect_command
    monkeypatch.setattr(main_window, "VoiceRecognizer", lambda *a, **k: voice)
    monkeypatch.setattr(main_window, "TextToSpeech", lambda *a, **k: MagicMock())
    for service in ("AppLauncher", "RPAService", "GoogleService"):
        monkeypatch.setattr(assistant_module, service, lambda *a, **k: MagicMock())
    for name in ("_apply_blur", "_remove_blur", "prompt_voice_enrollment_if_needed", "check_reminders"):
        monkeypatch.setattr(main_window.MainWindow, name, _nothing)
    monkeypatch.setattr(main_window.MainWindow, "_ensure_pin", lambda self: True)
    # Run commands at once instead of on a worker thread, so each step can be checked.
    monkeypatch.setattr(main_window.MainWindow, "_run_assistant_command_async",
                        lambda self, text, source: self._handle_async_assistant_result(
                            text, self.assistant.process_command(text), source))
    win = main_window.MainWindow()
    qtbot.addWidget(win)
    win.refresh_timer.stop()
    return win


def type_text(win, text):
    win.input_field.setText(text)
    win.process_input()
    return win.message_area.toPlainText()


@pytest.fixture(params=["typed", "spoken"])
def say(request, window):
    def speak(text):
        window.handle_voice_command(text)
        return window.message_area.toPlainText()

    return speak if request.param == "spoken" else lambda text: type_text(window, text)


def test_am_or_pm_answer_finishes_a_reminder(window, say):
    assert "AM or PM" in say("remind me at 5 to call mom")
    assert saved_reminders(window.assistant) == []
    say("pm")
    assert saved_reminders(window.assistant) == [("call mom", "2026-03-04 17:00")]


def test_missing_time_can_be_answered_in_steps(window, say):
    assert "When" in say("remind me to call mom")
    assert "AM or PM" in say("tomorrow at 5")
    say("am")
    assert saved_reminders(window.assistant) == [("call mom", "2026-03-05 05:00")]


def test_am_or_pm_answer_finishes_a_task(window, say):
    assert "AM or PM" in say("add task to create ui for tomorrow 4")
    say("p.m.")
    task = window.assistant.task_manager.get_pending_tasks()[0]
    assert (task["title"], task["due_date"]) == ("create ui", "2026-03-05 16:00:00")


def test_a_question_does_not_take_words_inside_a_sentence_as_the_answer(window, say):
    say("add task to create ui for tomorrow 4")
    say("i am busy")
    assert window.assistant.task_manager.get_pending_tasks() == []
    say("cancel")
    assert "balance" in say("check my balance").lower()


def test_delete_needs_yes(window, say):
    manager = window.assistant.task_manager
    task_id = manager.create_task("buy milk")["task_id"]
    for answer in ("no", "yes or no", "check my balance"):
        assert "buy milk" in say(f"delete task {task_id}")
        say(answer)
        say("yes")
        assert len(manager.get_pending_tasks()) == 1, answer
    say(f"delete task {task_id}")
    say("yes")
    assert manager.get_pending_tasks() == []


def test_a_late_yes_deletes_nothing(window, say, monkeypatch):
    manager = window.assistant.task_manager
    task_id = manager.create_task("buy milk")["task_id"]
    say(f"delete task {task_id}")
    real = main_window.time.monotonic
    monkeypatch.setattr(main_window, "time", MagicMock(monotonic=lambda: real() + 61))
    say("yes")
    assert len(manager.get_pending_tasks()) == 1
