# Golden phrases
"Actual" was observed at commit 1ce6700 by running the rule parser with `dateparser` stubbed to return None and scikit-learn absent. Update it when behaviour is fixed.

| Phrase | Expected | Actual at 1ce6700 |
|---|---|---|
| spent 12.50 on lunch | add_expense 12.50 | 12.0 |
| spent 1,500 rupees on rent | add_expense 1500 | 1.0 |
| spent twenty five rupees on tea | add_expense 25 | 5.0 |
| buy 2 coffees 150 rupees | 150, or ask | 2.0 |
| remind me in 2 hours to call mom | add_reminder +2h | add_expense 2.0 ("rs" in "hours") |
| add task finish this report | create_task | greeting ("hi" in "this") |
| add expense 50 for shipping | add_expense 50 | greeting |
| complete task 1 | complete_task 1 | create_task "complete 1" |
| delete task 3 | delete_task 3, confirmed | create_task "delete 3" |
| remind me at 5pm to call mom | add_reminder 17:00 | no date, title contains "pmm" |
| remind me tomorrow 5 am to run | 05:00 | 17:00 |
| check my balance | check_balance | chitchat |
| add income 2500 | add_income 2500 | chitchat |
| don't open chrome | no action | open_app chrome |
| for food add a 50 | add_expense 50 food | correct |
| add task to create ui for tomorrow 4 | create_task, ask AM/PM | correct |
| list tasks | list_tasks | correct |

## Voice router (`detect_command`)
| Phrase | Expected | Actual |
|---|---|---|
| i need to research my thesis | none | GOOGLE_SEARCH |
| we should go back home | none | PREV_SLIDE |
| it is a multitasking day | none | ADD_TASK |
| my colleague spent the weekend in goa | none | ADD_EXPENSE |
| delete task 3 | delete, confirmed | ADD_TASK |
| remind me tomorrow at 9 am (`parse_reminder_command`) | tomorrow 09:00 | the next 09:00, which can be today |
