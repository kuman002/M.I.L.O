# Patterns from this codebase
The incorrect examples for words, numbers, LLM output and list positions are from before phase A3 and are fixed. OCR and active window are still open.

## Word matching
Incorrect, `_fallback_parse`: `any(word in text_lower for word in ["hello", "hi", "hey"])` matches inside "this".
Correct, already used elsewhere in the file: `re.search(r"\b(click|tap)\b", text_lower)`.

## Normalizing before number parsing
Incorrect, `_normalize_text`: `re.sub(r"[^a-z0-9\s]", " ", t)` turns `12.50` into `12 50`, and the amount regex then takes the first number.
Correct: extract the amount from the raw text first (keep `.` and strip thousands separators), then normalize for intent matching. If two amounts remain, ask.

## Time next to a word that moves it
Incorrect: taking "6 pm" from "quarter to 6 pm", or 9 am tomorrow from "on the 5th at 9 am".
Correct, `_SHIFTED_RE` in `command_values.py`: treat the time as unclear and ask. When adding a time form, also test what happens when only part of it is recognised.

## LLM output
Incorrect, `parse`: `json.loads(response)` is accepted as is, confidence is set to 0.99, and any exception disables the LLM for the session.
Correct shape:
```python
data = json.loads(response)
if not isinstance(data, dict) or data.get("intent") not in ALLOWED_INTENTS or not isinstance(data.get("entities"), dict):
    return self._fallback_parse(text)   # this call only
```
Then coerce each entity: amount is finite and positive, date is `%Y-%m-%d %H:%M:%S`. The prompt's own reminder example (`"18:00:00"`) fails that check, and as text it sorts before any real date, so the reminder is due at once.

## List position versus database id
Incorrect, `list_tasks` prints positions 1..10 while `delete_task` uses the number as a primary key, so "delete task 1" can delete a different task.
Correct: print the id, or keep the last listing and map position to id, and confirm using the title.

## OCR click target
Incorrect, `find_text_center`: `text_lower not in target` lets a one-letter OCR fragment match any target.
Correct: exact or word-boundary match, refuse when several candidates are close, re-check the active window, then click.

## Active window
`ContextEngine` matches substrings of titles, so "knowledge" counts as the Edge browser. Check the process name before sending keys.
