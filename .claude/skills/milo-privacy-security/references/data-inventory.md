# Data inventory (commit 1ce6700)

| Data | Place | Protection | Retention |
|---|---|---|---|
| Finance type, category, amount, description | `finances` in `data/milo.db` | Fernet | until deleted |
| Finance type (expense or income) and row id | `user_activity` | none | no deletion path; category and amount removed in phase A4 |
| Finance date, tasks, habits, reminders | `data/milo.db` | none | until deleted |
| Previous database and vault key after a restore | `data/before-restore-*` | none | until the user deletes it; it can hold readable finance copies from before A4 |
| Titles of deleted tasks | `user_activity.activity_data` | none | no deletion path |
| Vault key | `assets/.vault_key` or `VAULT_MASTER_KEY` | file permissions | no rotation or backup |
| PIN hash and salt | `assets/.pin_hash`, `assets/.pin_salt` | PBKDF2 | until deleted |
| Voice profile | `assets/.eagle_profile` | none | no deletion control in the UI |
| Webcam photos after 3 wrong PINs | `assets/.intruder/` | none | unlimited, no notice |
| Gmail token | `data/token.pickle` | none | until revoked |
| Transcripts, typed text, command results | console output | none | depends on the terminal |

# Network egress
| Destination | Trigger | Data |
|---|---|---|
| Hugging Face | Whisper model not cached | model name |
| EasyOCR model host (library behaviour, not verified) | first OCR click | none known |
| Picovoice (library behaviour, not verified) | Eagle start with an access key | access key |
| Google Search | search intents, including false matches such as "research" | spoken or typed words |
| Gmail API | read-email handler with an existing token | read-only mail access |
| Ollama | each command when installed | command text, to the local server |

Audio is transcribed locally. No code path uploads the database.
