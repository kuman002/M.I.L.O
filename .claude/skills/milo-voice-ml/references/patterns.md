# Patterns from this codebase (commit 1ce6700)

## Speaker check
Incorrect, `_verify_speaker`: returns True when biometrics are missing, when the score is None, and on any exception.
Correct when a profile exists: only a numeric score at or above the threshold passes. With no profile, say in the UI that voice is unrestricted.
Eagle has no replay detection in this code, so a match must not unlock deletes or replace the PIN.

## Enrollment loop
Incorrect, `enroll_audio_bytes`: the final `return` is inside `for frame in ...`, so one frame of each recording is used. Confirmed with a counting fake: 20 frames supplied, 1 consumed.
Correct: return after the loop, or when progress reaches 100.
Also check scale handling: `if 0.0 <= percent <= 1.0: percent *= 100` reads a genuine 1 percent as complete.

## Feature mismatch
Incorrect: `action_mapping.get(last_action_str, 0)` where `last_action_str` is an intent such as `create_task`. The feature is always 0.
Correct: train on the vocabulary logged at runtime, and raise on unknown keys in tests.

## Classifier thresholds
`_fallback_parse` needs 0.72 or 0.78. A pure-Python re-implementation of the TF-IDF and logistic regression setup peaked at 0.30 on its own training phrases, so those branches look unreachable. Confirm with scikit-learn before relying on the exact number.

## Honest wording
Incorrect: "Based on your routine, there is a 64% chance..." from invented rows.
Correct: label it a general tip until it is trained on the user's own data with consent.
