# Oracle Cloud Always Free deployment

This bot uses Telegram long polling and SQLite. For a no-monthly-compute-cost setup that keeps its local database on disk, use an Oracle Cloud **Always Free eligible** VM with its boot/block volume. Do not choose paid shapes or resources.

## Important free-tier notes

- Oracle advertises Always Free compute resources, including eligible AMD micro instances and Ampere A1 capacity, subject to home-region capacity and eligibility.
- Account signup requires a valid payment card for identity verification. Oracle may place a temporary authorization hold. Stay within resources explicitly marked **Always Free**; do not provision paid resources.
- Availability is not guaranteed in every region, and idle-resource policies may apply.
- This setup is a normal VM running the existing polling bot, so it does not need a paid Render worker or Render persistent disk.

Official details: https://www.oracle.com/cloud/free/ and https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm

## Prepare the VM

1. Create an Oracle Cloud Free Tier account yourself and select a home region. Create only an **Always Free eligible** VM (for example, VM.Standard.E2.1.Micro or an eligible VM.Standard.A1.Flex size). Do not select a paid shape.
2. Use Ubuntu 22.04/24.04 and allow SSH access. Keep the VM's boot volume within the Always Free allowance.
3. SSH into the VM and install Git:
   `sudo apt-get update && sudo apt-get install -y git`
4. Clone this private repository using your own GitHub authentication method, then enter the repository directory.
5. Run: `sudo bash deploy/oracle-cloud/install.sh`
6. Put your BotFather token into `/etc/sm-gmail-farmer-bot.env` (the installer creates it with a placeholder). The admin ID and persistent database path are already populated.
7. Start the bot:
   `sudo systemctl enable --now sm-gmail-farmer-bot`
8. Check status/logs:
   `sudo systemctl status sm-gmail-farmer-bot`
   `sudo journalctl -u sm-gmail-farmer-bot -f`

The SQLite database is stored at `/var/lib/sm-gmail-farmer-bot/data.sqlite3`, outside the app directory, so updating code does not replace it. Back it up regularly.

## Updating the bot

From the repository directory:
`git pull`
`sudo bash deploy/oracle-cloud/install.sh`
`sudo systemctl restart sm-gmail-farmer-bot`

Never put BOT_TOKEN into GitHub, commit it, or send it in chat.
