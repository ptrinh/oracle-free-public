#!/bin/bash
# Cài kuma-agent trên A1 (chạy bằng sudo, từ thư mục chứa file). Không in secret.
set -e
cd "$(dirname "$0")"
install -m 755 kuma-agent /usr/local/sbin/kuma-agent
install -m 644 kuma-agent.service /etc/systemd/system/kuma-agent.service
if [ ! -f /etc/kuma-agent.conf ]; then
  umask 077
  . /etc/disk-guard.conf
  cat > /etc/kuma-agent.conf <<C
# kuma-agent: secret chung với Uptime Kuma (header X-Kuma-Secret) và bot Telegram (lấy từ disk-guard)
SECRET=$(openssl rand -hex 24)
TG_TOKEN=$TG_TOKEN
TG_CHAT=$TG_CHAT
BIND=172.17.0.1
PORT=8790
# host của monitor -> thứ được phép tự sửa. Host không có ở đây: chỉ chẩn đoán từ ngoài, không sửa gì.
HINTS={"www.example.com": ["my-web-container", "cloudflared.service"], "status.example.com": ["@a1-health", "health-web"]}
C
fi
mkdir -p /var/lib/kuma-agent; chmod 700 /var/lib/kuma-agent; touch /var/log/kuma-agent.log; chmod 600 /var/log/kuma-agent.log
docker exec -u agent rdesktop mkdir -p /home/agent/kuma-agent/no-telegram
systemctl daemon-reload; systemctl enable -q kuma-agent; systemctl restart kuma-agent
sleep 2; systemctl is-active kuma-agent
