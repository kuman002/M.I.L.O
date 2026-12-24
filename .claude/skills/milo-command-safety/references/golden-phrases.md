# Golden phrases
All of these pass since phase A3, by rule and by voice. They are tests in `tests/test_commands.py`, which holds the full list. "Before A3" shows how each one failed, to help recognise the same mistake again. Add new phrases to the test file, not here.

| Phrase | Expected | Before A3 |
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
| remind me at 6 pm to call mom | add_reminder 18:00 | add_reminder without a date, which then fails |
| remind me to stretch in 30 minutes | add_reminder +30 min | add_reminder without a date, which then fails |
| remind me tomorrow at 9 am to submit report | add_reminder | create_task without a date |
| check my balance | check_balance | chitchat |
| add income 2500 | add_income 2500 | chitchat |
| don't open chrome | no action | open_app chrome |
| for food add a 50 | add_expense 50 food | correct |
| add task to create ui for tomorrow 4 | create_task, ask AM/PM | correct |
| list tasks | list_tasks | correct |

## Voice router (`detect_command`)
| Phrase | Expected | Before A3 |
|---|---|---|
| i need to research my thesis | none | GOOGLE_SEARCH |
| we should go back home | none | PREV_SLIDE |
| it is a multitasking day | none | ADD_TASK |
| my colleague spent the weekend in goa | none | ADD_EXPENSE |
| delete task 3 | delete, confirmed | ADD_TASK |
| remind me tomorrow at 9 am (voice) | tomorrow 09:00 | the next 09:00, which can be today |
