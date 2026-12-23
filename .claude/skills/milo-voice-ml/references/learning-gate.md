# Gate for learning from user feedback
Current state: not ready. Nothing records corrections, there is no evaluation set, and models are unversioned pickles.

All of these are required, in order:
1. **Consent and capture.** Opt-in. Store phrase, predicted intent and entities, correction, parser route, model and prompt version. Leave out amounts, names and email text.
2. **Curation.** A person reviews examples before they enter a dataset. Datasets are immutable and versioned. Users can delete their data.
3. **Offline evaluation.** A frozen test set, never trained on. Report per-intent accuracy, entity accuracy and false-action rate against the current version and against rules alone.
4. **Approval.** A person approves each release after seeing the comparison. No scheduled or automatic retraining, and no self-modifying prompts or code.
5. **Release.** Non-pickle artifact with checksum, data version, library versions and an active-version record.
6. **Rollback.** One step back to the previous version, tested before release.

Reject a change that skips a step, and name the step.
