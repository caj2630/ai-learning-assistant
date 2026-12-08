#!/usr/bin/env bash
# Bootstrap a fresh Debian/Ubuntu VM for the AI Learning Assistant.
# Run as the normal login user (the script uses sudo), not as root.
#
#   bash deploy/vm_bootstrap.sh
#
# Installs Docker + Compose, adds 1 GB swap (e2-micro has 1 GB RAM),
# opens SSH/HTTP/HTTPS, and installs rclone for object-storage backups.

set -euo pipefail

if [[ ${EUID} -eq 0 ]]; then
  echo "Run as the normal login user (it will use sudo), not root." >&2
  exit 1
fi

sudo apt-get update
sudo apt-get install -y ca-certificates curl git ufw

# 1 GB swap keeps pip/uvicorn comfortable on a 1 GB instance.
if ! swapon --show | grep -q .; then
  sudo fallocate -l 1G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || \
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
fi

if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "${USER}"
fi

sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable

if ! command -v rclone >/dev/null 2>&1; then
  curl -fsSL https://rclone.org/install.sh | sudo bash
fi

cat <<'EOF'
Bootstrap complete.

Next:
  1. Log out and back in (or run `newgrp docker`) so docker works without sudo.
  2. sudo git clone <repo> /opt/ai-learning-assistant
     sudo chown -R "$USER": /opt/ai-learning-assistant
  3. cd /opt/ai-learning-assistant && cp backend/.env.example backend/.env
  4. Fill backend/.env (see docs/deploy.md), then:
     DOMAIN=<api-domain> docker compose up -d --build
  5. Install the backup cron from deploy/crontab.example.
EOF
