#!/usr/bin/env bash
# Foydalanish:
#   ./deploy.sh docker   — Docker Compose orqali (tavsiya etiladi)
#   ./deploy.sh systemd  — konteynersiz, venv + systemd orqali
set -euo pipefail

MODE="${1:-docker}"

if [[ "$MODE" == "docker" ]]; then
    echo "🐳 Docker orqali deploy qilinmoqda..."
    if [[ ! -f .env ]]; then
        echo "❌ .env fayli topilmadi. .env.example asosida yarating."
        exit 1
    fi
    docker compose pull --ignore-pull-failures
    docker compose build
    docker compose up -d --remove-orphans
    docker compose ps

elif [[ "$MODE" == "systemd" ]]; then
    echo "⚙️  systemd orqali deploy qilinmoqda..."
    if [[ ! -f .env ]]; then
        echo "❌ .env fayli topilmadi. .env.example asosida yarating."
        exit 1
    fi
    python3 -m venv .venv
    source .venv/bin/activate
    pip install --upgrade pip
    pip install -r requirements.txt
    alembic upgrade head
    deactivate

    sudo cp bot.conf /etc/systemd/system/telegram-forwarder-bot.service
    sudo cp worker.conf /etc/systemd/system/telegram-forwarder-worker.service
    sudo systemctl daemon-reload
    sudo systemctl enable --now telegram-forwarder-bot telegram-forwarder-worker
    sudo systemctl restart telegram-forwarder-bot telegram-forwarder-worker
    sudo systemctl status telegram-forwarder-bot telegram-forwarder-worker --no-pager

else
    echo "❌ Noma'lum rejim: $MODE (docker yoki systemd bo'lishi kerak)"
    exit 1
fi

echo "✅ Deploy yakunlandi."
