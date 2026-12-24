"""Saves are correct, all-or-nothing and safe from several threads (DAT-02, DAT-07). Synthetic data only."""

import sqlite3
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from core import security  # noqa: E402
from database.database import Database  # noqa: E402
from managers.finance_manager import FinanceManager  # noqa: E402
from managers.habit_manager import HabitManager  # noqa: E402
from managers.task_manager import TaskManager  # noqa: E402


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(security, "_load_env_file", lambda base_dir: None)
    monkeypatch.setenv("VAULT_MASTER_KEY", Fernet.generate_key().decode())
    database = Database(str(tmp_path / "test.db"))
    yield database
    database.close()


def in_thread(function, *args):
    with ThreadPoolExecutor(1) as pool:
        return pool.submit(function, *args).result(timeout=20)


def test_240_parallel_saves_are_all_correct(db):
    finance, tasks = FinanceManager(db), TaskManager(db)
    start = threading.Barrier(8)

    def save(worker):
        start.wait()
        results = []
        for i in range(15):
            number = worker * 15 + i
            results.append(("money", number, finance.add_income("salary", number + 1)))
            results.append(("task", number, tasks.create_task(f"task {number}")))
            finance.get_balance()
            tasks.get_pending_tasks()
        return results

    with ThreadPoolExecutor(8) as pool:
        results = [r for part in pool.map(save, range(8)) for r in part]

    assert len(results) == 240
    assert [r for r in results if not r[2]["success"]] == []
    amounts = {t["id"]: t["amount"] for t in db.get_all_transactions()}
    titles = {t["id"]: t["title"] for t in db.get_tasks()}
    assert amounts == {r["transaction_id"]: n + 1 for kind, n, r in results if kind == "money"}
    assert titles == {r["task_id"]: f"task {n}" for kind, n, r in results if kind == "task"}
    assert finance.get_balance() == sum(range(1, 121))


def test_failed_save_leaves_nothing_behind_and_does_not_block_other_threads(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.log_habit(999)
    assert not db.conn.in_transaction
    assert in_thread(db.add_task, "saved by another thread")


def test_deleted_tasks_disappear_from_the_cached_list(db):
    tasks = TaskManager(db)
    first, second = (tasks.create_task(name)["task_id"] for name in ("first", "second"))
    assert len(tasks.get_pending_tasks()) == 2
    assert tasks.delete_task(first)["success"]
    assert [t["id"] for t in tasks.get_pending_tasks()] == [second]
    assert tasks.complete_task(second)["success"]
    assert tasks.clear_completed_tasks()["deleted_count"] == 1
    assert db.get_tasks() == []


def test_every_thread_enforces_foreign_keys(db):
    with pytest.raises(sqlite3.IntegrityError):
        in_thread(db.log_habit, 999)


def test_closed_database_refuses_every_thread(db):
    db.close()
    for add in (db.add_task, lambda title: in_thread(db.add_task, title)):
        with pytest.raises(sqlite3.ProgrammingError):
            add("too late")


def test_habit_is_deleted_with_its_log_or_not_at_all(db):
    habit = db.add_habit("walk")
    db.log_habit(habit)
    db.conn.execute("CREATE TRIGGER stop BEFORE DELETE ON habits BEGIN SELECT RAISE(ABORT, 'synthetic'); END")
    with pytest.raises(sqlite3.IntegrityError):
        db.delete_habit(habit)
    assert db.get_habit_stats(habit)["completed_count"] == 1
    db.conn.execute("DROP TRIGGER stop")
    db.delete_habit(habit)
    assert db.get_habits() == [] and db.get_habit_stats(habit)["completed_count"] == 0


@pytest.mark.parametrize("amount", ["nan", float("nan"), float("inf"), float("-inf"), -5, 0, None, "abc"])
@pytest.mark.parametrize("add", ["add_income", "add_expense"])
def test_invalid_amount_is_refused(db, add, amount):
    finance = FinanceManager(db)
    assert finance.bulk_add_transactions([{"type": add[4:], "category": "food", "amount": amount}])["failed_count"] == 1
    assert getattr(finance, add)("food", amount)["success"] is False
    assert db.get_all_transactions() == [] and finance.get_balance() == 0


def test_amount_given_as_text_is_saved_and_reported_as_saved(db):
    assert FinanceManager(db).add_expense("food", "12.50")["success"]
    assert [t["amount"] for t in db.get_all_transactions()] == [12.5]


@pytest.mark.parametrize("old_amount", [float("nan"), float("inf")])
def test_invalid_amount_saved_by_an_old_version_does_not_break_the_balance(db, old_amount):
    db.add_transaction("income", "salary", 100.0)
    db.add_transaction("expense", "food", old_amount)
    assert FinanceManager(db).get_balance() == 100.0


def test_failed_activity_log_does_not_report_a_saved_expense_as_failed(db):
    db.conn.execute("DROP TABLE user_activity")
    assert FinanceManager(db).add_expense("food", 5)["success"]
    assert TaskManager(db).create_task("task")["success"]
    assert HabitManager(db).add_habit("walk")["success"]


@pytest.mark.parametrize("manager_type", [FinanceManager, TaskManager, HabitManager])
def test_value_read_before_a_save_is_not_cached_after_it(db, manager_type):
    manager = manager_type(db)
    get = manager._get_cached_tasks if manager_type is TaskManager else manager._get_cached_data

    def slow_read():
        manager._invalidate_cache()  # another thread saves while this read is running
        return "old"

    assert get("key", slow_read) == "old"
    assert get("key", lambda: "new") == "new"
