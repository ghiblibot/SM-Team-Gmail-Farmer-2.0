#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_DIR="/opt/sm-team-gmail-farmer-2"
DATA_DIR="/var/lib/sm-team-gmail-farmer-2"
ENV_FILE="/etc/sm-team-gmail-farmer-2.env"
SERVICE_FILE="/etc/systemd/system/sm-team-gmail-farmer-2.service"

if [[ $EUID -ne 0 ]]; then
  echo "Run with: sudo bash deploy/oracle-cloud/install.sh"
  exit 1
fi
if [[ ! -f "$REPO_DIR/app.py" ]]; then
  echo "Run this script from a checked-out repository."
  exit 1
fi

apt-get update
apt-get install -y python3 python3-venv python3-pip rsync

if ! id smgmailbot >/dev/null 2>&1; then
  useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin smgmailbot
fi

install -d -o smgmailbot -g smgmailbot "$APP_DIR" "$DATA_DIR"
rsync -a --delete --exclude '.git' --exclude '.venv' "$REPO_DIR/" "$APP_DIR/"
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"
chown -R smgmailbot:smgmailbot "$APP_DIR" "$DATA_DIR"

install -m 0644 "$REPO_DIR/deploy/oracle-cloud/sm-team-gmail-farmer-2.service" "$SERVICE_FILE"
if [[ ! -f "$ENV_FILE" ]]; then
  cat > "$ENV_FILE" <<'ENVVARS'
BOT_TOKEN=PUT_BOTFATHER_TOKEN_HERE
ADMIN_IDS=8222410406
DATABASE_PATH=/var/lib/sm-team-gmail-farmer-2/data.sqlite3
ENVVARS
  chmod 600 "$ENV_FILE"
  chown root:root "$ENV_FILE"
  echo "Created $ENV_FILE. Add BOT_TOKEN there, then run:"
  echo "  sudo systemctl daemon-reload"
  echo "  sudo systemctl enable --now sm-team-gmail-farmer-2"
else
  echo "Kept existing environment file unchanged: $ENV_FILE"
  echo "After updating code, restart with: sudo systemctl restart sm-team-gmail-farmer-2"
fi
systemctl daemon-reload
