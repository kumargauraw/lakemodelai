#!/usr/bin/env bash
# LakeModel AI — Ubuntu 24.04 / 22.04 AWS EC2 Backend Setup Script
# Usage: sudo bash deploy/aws_ec2_setup.sh api.lakemodelai.kwwlabs.dev
set -euo pipefail

API_DOMAIN="${1:-api.lakemodelai.kwwlabs.dev}"
APP_DIR="/opt/lakemodelai"

echo "==> Installing Python, Git, and Caddy..."
apt-get update -y
apt-get install -y python3 python3-venv python3-pip git curl debian-keyring debian-archive-keyring apt-transport-https

if ! command -v caddy >/dev/null 2>&1; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | tee /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -y
  apt-get install -y caddy
fi

if [ ! -d "$APP_DIR" ]; then
  echo "==> Cloning LakeModel AI into $APP_DIR..."
  git clone https://github.com/kumargauraw/lakemodelai.git "$APP_DIR"
else
  echo "==> Updating existing repo in $APP_DIR..."
  git -C "$APP_DIR" pull --ff-only
fi

chown -R ubuntu:ubuntu "$APP_DIR"

echo "==> Setting up Python virtual environment & installing dependencies..."
sudo -u ubuntu bash -c "
  cd $APP_DIR/backend
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
"

if [ ! -f "$APP_DIR/backend/.env" ]; then
  cp "$APP_DIR/.env.example" "$APP_DIR/backend/.env"
  chown ubuntu:ubuntu "$APP_DIR/backend/.env"
  echo "==> Created $APP_DIR/backend/.env from .env.example — edit it to add SMTP/Twilio & production settings!"
fi

echo "==> Installing systemd service..."
cp "$APP_DIR/deploy/lakemodel-backend.service" /etc/systemd/system/lakemodel-backend.service
systemctl daemon-reload
systemctl enable --now lakemodel-backend.service

echo "==> Configuring Caddy HTTPS reverse proxy for $API_DOMAIN..."
sed "s/api.lakemodelai.kwwlabs.dev/$API_DOMAIN/g" "$APP_DIR/deploy/Caddyfile" > /etc/caddy/Caddyfile
systemctl enable --now caddy
systemctl reload caddy

echo "==> Verifying local backend health..."
sleep 2
curl -fsS http://127.0.0.1:8000/api/health && echo ""
echo "Done! Next: edit $APP_DIR/backend/.env and run 'sudo systemctl restart lakemodel-backend'."
