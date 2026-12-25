# SM Team Gmail Farmer 2.0 — External source integration

This repository currently keeps the existing bot workflow and its fictional/demo profile behavior. The external source bot has not yet been connected because its supported API or export format has not been supplied.

## Preserved behavior
- Existing prices and price-setting commands remain controlled by the 2.0 bot.
- Existing admin ID is configured through `ADMIN_IDS`.
- Existing admin review flow remains in this bot.
- The original bot repository is separate and must not be modified by this project.
- Use a separate database file for this deployment (default: `data.sqlite3`).

## Integration boundary
When the source bot is ready, connect it only through an official, documented API or an explicit export/webhook designed for this purpose. Do not automate Telegram user-account login, collect Telegram OTP/2FA codes, or import real Gmail account credentials. The supported payload must represent fictional/demo profiles only and must not contain credentials for real third-party accounts.

Suggested demo-only event fields:
- `external_id`: unique source event ID (for idempotency)
- `display_name`: fictional/demo display name
- `profile_type`: fixed to `NEW MAIL`
- `created_at`: source timestamp

The integration must reject duplicate `external_id` values, validate all fields, authenticate the source with a secret stored only in the host's environment, and create a normal pending profile so the existing admin review screen remains authoritative.

## Values to configure at deployment time
- `BOT_TOKEN`: token created with BotFather; enter it directly in the hosting provider's secret/environment-variable UI.
- `ADMIN_IDS`: existing admin ID (already set in the sample environment file).
- `DATABASE_PATH`: a database path dedicated to this 2.0 deployment.
- Source API URL and source shared secret: add only after the source bot's official integration method is confirmed.

Never commit real tokens, API keys, shared secrets, OTPs, or passwords to GitHub. Do not send them in chat.
