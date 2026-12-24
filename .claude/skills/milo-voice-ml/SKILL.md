---
name: milo-voice-ml
description: Reviews M.I.L.O.'s speech pipeline and machine learning - Whisper transcription, noise handling, Picovoice Eagle speaker enrollment and verification, text-to-speech, the TF-IDF intent classifier and the RandomForest suggestion engine. Use for changes to src/voice, suggestion_engine.py, EagleSpeakerVerifier, model downloads, thresholds or training data, for questions such as "is the 0.7 threshold for my voice any good?", for enrollment that never finishes, for accuracy claims, or for any plan to make MILO learn from user behaviour.
---

# M.I.L.O. voice and ML

## Scope
Audio capture through transcript, speaker identity, speech output, and every trained or downloaded model. What a transcript is allowed to do belongs to `milo-command-safety`; GUI threading belongs to `milo-qt-runtime`.

## Verified context
- Voice SDK: `pveagle` is pinned to 2.0.1. Version 3.x changed `create_recognizer` and `process`, so every voice would be rejected once a profile exists. Do not raise the pin without changing `security.py`. See [references/patterns.md](references/patterns.md).
- `VoiceRecognizer` in `src/voice/voice_recognition_optimized.py`: `_listen_loop` (daemon thread) -> `_verify_speaker` -> `transcribe_audio_memory` -> callback. No wake word is required; every accepted transcript is processed.
- `EagleSpeakerVerifier` in `src/core/security.py` handles enrollment, scoring and `delete_profile`. With a saved profile, `_verify_speaker` accepts only a score at or above the threshold and tells the window through `on_rejected`. Without one, everyone is accepted. Replacing or removing a profile needs the PIN. The 0.7 threshold and the averaging were never measured with the real engine.
- `MiloSuggestionEngine` in `src/managers/suggestion_engine.py` trains on 16 hand-written rows and is presented as "Based on your routine" in `src/gui/main_window.py`.
- `NLPParser._init_intent_classifier` trains on 18 phrases in 10 classes at each start.
- `TextToSpeech` in `src/voice/text_to_speech.py` owns one worker thread and queue.

## Procedure
1. State whether speaker verification is meant as a convenience filter or an access control. Then check each outcome: no profile, unavailable, None, exception, low score. An access control must reject all of them once a profile is enrolled.
2. For enrollment, confirm every frame of a recording is consumed and progress comes from the real profiler. Tests that mock `enroll_audio_bytes` cannot show this.
3. For any threshold, ask for the measured score distribution. A constant without data is a finding.
4. For features, compare training values with runtime values. `action_mapping` keys and `last_action` intent names currently share only `none`.
5. For model changes, check origin, pinned revision, licence, storage format, version tag and rollback.
6. For learning from users, apply the gate in [references/learning-gate.md](references/learning-gate.md).
7. Compare with [references/patterns.md](references/patterns.md).

## Security and performance
- `pickle.load` runs code from the file. New persistence must not use it.
- Transcripts and synthetic speech are printed to the console in several places; do not add more.
- Whisper loads on the GUI thread at startup. Report latency only when measured, with hardware, model size and clip length.

## Severity
- Critical: untrusted file or audio leads to code execution or to acting as the enrolled user.
- High: verification or enrollment does not do what the UI says; invented data shown as learned behaviour.
- Medium: missing evaluation, unpinned model, silent quality loss.
- Low: tuning and naming.

## Verification
Use the fake SDK in `tests/test_voice_profile.py`, `VoiceRecognizer.__new__` to skip model loading, and synthetic arrays. Never open a real microphone: `test_TC_ENROLL_01` and `test_TC_ENROLL_05` do when one is present, and `tests/test_voice.py` does when run as a script.

## Plugins
- `ecc:mle-reviewer` agent and `ecc:mle-workflow` for evaluation and release practice.
- `/insecure-defaults:audit` for the fail-open class; for a specific bypass claim, ask the `ecc:security-reviewer` agent to refute it, or use `fp-check:fp-check` if the session lists it.

## Output
Per finding: ID, severity, confidence, `file:line`, scenario -> outcome, measured or inferred, fix, test. For model changes add dataset size and origin, metric, baseline, version.

## Done when
All five verification outcomes are listed with results, each threshold has evidence or a finding, and no accuracy number is quoted without its dataset and size.
