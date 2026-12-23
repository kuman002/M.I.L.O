---
name: milo-command-safety
description: Reviews how M.I.L.O. turns voice or typed text into actions - NLP parsing, LLM output handling, intent dispatch, app/file launching and desktop automation. Use whenever a change touches nlp_parser.py, assistant.py process_command, detect_command, app_launcher.py, rpa_service.py or computer_use.py, when adding an intent or voice command, or on any casual report such as "I said X and it did Y instead", "it added an expense", MILO "did the wrong thing", misheard a command, parsed a wrong amount or date, or clicked or typed in the wrong place.
---

# M.I.L.O. command safety

A wrong parse here is not a cosmetic bug: it writes a finance row, deletes a task, or types into whatever window has focus. Treat every parser result, rule-based or LLM, as untrusted input.

## Scope
Covers text -> intent -> entities -> authorization -> action. Not covered: audio capture and models (`milo-voice-ml`), storage correctness (`milo-data-integrity`), keys, PIN and egress (`milo-privacy-security`).

## Verified context
- Typed text: `src/gui/main_window.py` `process_input` -> worker thread -> `MILOAssistant.process_command` in `src/assistant.py`.
- Voice: `VoiceRecognizer.detect_command` in `src/voice/voice_recognition_optimized.py` routes first (substring match), then `handle_voice_command` either acts directly or calls `process_command`. The same words can therefore behave differently by voice and by text.
- `NLPParser.parse` in `src/nlp/nlp_parser.py` uses Ollama, else `_fallback_parse`. After one LLM exception `_llm_disabled` stays set until restart.
- `process_command` handles more intents than either parser route can produce. Check reachability before rating a handler.
- Sinks: `os.startfile` and `subprocess.Popen` in `src/managers/app_launcher.py`; keystrokes and clicks in `src/automation/rpa_service.py` and `src/automation/computer_use.py`.

## Procedure
1. List the intents changed. For each, record: rule route, LLM prompt, voice route, handler, sink. Flag any that are handled but unreachable, or reachable but unhandled.
2. Trace the phrases in [references/golden-phrases.md](references/golden-phrases.md) through the changed code, then add near-miss phrases for the new behaviour (word fragments, negation, two numbers, AM/PM).
3. For LLM output, check in order: intent is on an allowlist, `entities` is a dict, each value has the expected type and range, failure returns `unknown` for that call only.
4. For every sink ask: who authorized this, was the target re-checked immediately before acting, and what happens if the parse was wrong? Deletes, file opens, typing and clicking need confirmation that names the exact target.
5. Compare with the patterns in [references/patterns.md](references/patterns.md).

## Security and performance
- Email content does not reach the LLM today. If a change feeds email, OCR text or web content to it, treat that as indirect prompt injection and raise the review level.
- `llm.invoke` has no timeout, and voice ADD_TASK / ADD_EXPENSE call `process_command` on the GUI thread.

## Severity
- Critical: untrusted content or bystander speech can delete data, open files or run commands without confirmation.
- High: a normal phrase performs a different action or stores a wrong amount, date or target.
- Medium: a normal phrase is refused or lost, with visible feedback.
- Low: wording, unreachable handlers.

## Verification
Call `NLPParser` directly with `_llm_disabled = True`, and a fake `llm` object for LLM cases. Replace `app_launcher` and `rpa` with mocks. Never let a test press keys, click or open files.

## Plugins
- `ecc:security-reviewer` agent for an independent pass; `ecc:agent-security-hardening` if tools or untrusted content are added to the LLM.
- `variant-analysis:variant-analysis` once a parsing bug is confirmed (substring matching recurs across both routers).
- Before reporting anything as exploitable, try to disprove it: trace it from input to effect and reproduce it in a scratch copy, or ask the `ecc:security-reviewer` agent to refute it. Use `fp-check:fp-check` only if the session lists it.

## Output
Per finding: ID, severity, confidence, `file:line`, input phrase -> actual -> expected, route (rule / LLM / voice), fix, regression phrase. Separate confirmed (executed) from traced by reading.

## Done when
Every changed intent has a reachability row, all golden phrases are rechecked, and each sink touched has a named authorization step or a finding.
