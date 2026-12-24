# Patterns from this codebase (commit 1ce6700)

## Speaker check
Incorrect, `_verify_speaker` before phase A6: returns True when biometrics are missing, when the score is None, and on any exception.
Correct when a profile exists: only a numeric score at or above the threshold passes. With no profile, say in the UI that voice is unrestricted. Call `reset()` before each utterance, or the score of the previous speaker carries over.
The score is the average over the phrase, so a second speaker inside the same phrase can pass.
Eagle has no replay detection in this code, so a match must not unlock deletes or replace the PIN.

## Enrollment loop
Incorrect, `enroll_audio_bytes` before phase A6: the final `return` is inside `for frame in ...`, so one frame of each recording is used. Confirmed with a counting fake: 20 frames supplied, 1 consumed.
Correct: send the whole recording in one `enroll` call, and continue until 100 percent or 10 recordings without progress. A fixed number of recordings can end too early.
The SDK reports 0 to 100. The old `if 0.0 <= percent <= 1.0: percent *= 100` read a genuine 1 percent as complete.

## Eagle SDK versions (checked against the published packages, without an access key)
| pveagle | `create_recognizer(speaker_profiles=)` and `process(pcm)` | Enrollment with 512-sample frames |
|---|---|---|
| 1.0.4, 2.0.1 | match `security.py` | too short: these versions return AUDIO_TOO_SHORT below `min_enroll_samples` |
| 3.0.0 to 3.0.2 | TypeError, so everyone is rejected when a profile exists | frames are correct, but the last step calls `create_recognizer` and fails |

Since phase A6 the code matches 2.0.1 for both. It was checked against the package source and a fake SDK, not with a real key or voice. Profiles made with 3.x may not load in 2.0.1 (not tested); they are then rejected and can be replaced.

## Feature mismatch
Incorrect: `action_mapping.get(last_action_str, 0)` where `last_action_str` is an intent such as `create_task`. The feature is always 0.
Correct: train on the vocabulary logged at runtime, and raise on unknown keys in tests.

## Classifier thresholds
`_fallback_parse` needs 0.72 or 0.78. With scikit-learn 1.9.1 the highest confidence measured on test phrases was 0.29 (median 0.16), so those branches had no effect.

## Honest wording
Incorrect: "Based on your routine, there is a 64% chance..." from invented rows.
Correct: label it a general tip until it is trained on the user's own data with consent.
