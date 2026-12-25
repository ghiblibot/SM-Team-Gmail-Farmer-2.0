# SM Team Gmail Farmer 2.0

Telegram bot with user and admin menus, virtual profile submissions, task review, a USD wallet, gift cards and withdrawal requests.

## Safe operating scope
Profiles are fictional internal records only. This bot does not create, sell, farm, or deliver real Gmail accounts. Never request or submit Gmail passwords, 2FA codes, authenticator screenshots, QR codes, recovery codes, or other authentication secrets.

## Setup
1. Use Python 3.11 or newer.
2. Install dependencies: `pip install -r requirements.txt`
3. Copy `.env.example` to `.env`.
4. Set `BOT_TOKEN` from BotFather in your hosting provider's secret/environment settings.
5. Set `ADMIN_IDS` to the comma-separated numeric Telegram IDs of authorized admins.
6. Run: `python app.py`

## Admin commands
- `/setrate 120` — set approximate BDT per USD for display.
- `/setminimum 1` — set minimum withdrawal amount in USD.
- `/giftcard 5` — create a single-use gift card worth USD 5.
- `/credit USER_ID 2.50` — manually credit a member.
- `/approve_profile ID` / `/reject_profile ID` — review a virtual profile request.\n- `/demo_job USER_ID [LABEL]` — create an internal-only demo record using a reserved `example.test` address. It does not contact external websites or create an email account.\n- `/demo_jobs` — show counts and the latest demo records.
- `/xgodo_link TASK_ID TELEGRAM_USER_ID [JOB_ID]` — associate an existing task from your own Xgodo account with a Telegram member.
- `/xgodo_check [TASK_ID]` — read the task status and timestamps from Xgodo's official API; this command is read-only and never submits or changes tasks.

### Xgodo read-only status integration
Set `XGODO_API_KEY` in the hosting provider's private Environment/Secrets settings (do not commit it, send it in Telegram, or put it in chat). The bot uses `POST /api/v2/tasks/details` with Bearer authentication to read task details. Link only genuine task IDs accessible to that Xgodo account. The integration does not create Gmail accounts, submit task proofs, or mark a task complete. The Xgodo account must provide a Client API key; a website username/password is not used by this API integration.\n- `/demo_status JOB_ID submitted|pending|processing|approved|rejected` — update a demo record and notify its user.
- `/approve_task ID 0.17` / `/reject_task ID` — review a task and optionally credit its reward.
- `/approve_withdraw ID` / `/reject_withdraw ID` — review a withdrawal. Approval marks it approved; payment must be processed manually.

## Free server deployment
The recommended no-monthly-compute-cost option for this polling bot is an Oracle Cloud **Always Free eligible** VM. It keeps the existing polling architecture and SQLite database on the VM's boot volume. Follow [the Oracle Cloud deployment guide](deploy/oracle-cloud/README.md).

Do not use a Render Free Web Service for this current build: it sleeps after inactivity and its local SQLite data is ephemeral. Render's Free Postgres also expires after 30 days. Do not provision paid Render resources.

The database path defaults to `data.sqlite3`. On the Oracle VM installer, it is set to `/var/lib/sm-gmail-farmer-bot/data.sqlite3`, separate from the application code so updates do not overwrite it.

Oracle account signup requires payment-card verification; Always Free eligible resources are $0 within the published limits. Never select a paid shape or resource.