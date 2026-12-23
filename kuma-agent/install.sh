#!/bin/bash
# Install kuma-agent on A1 (run with sudo, from the folder containing the files). Prints no secrets.
set -e
cd "$(dirname "$0")"
install -m 755 kuma-agent /usr/local/sbin/kuma-agent
install -m 644 kuma-agent.service /etc/systemd/system/kuma-agent.service
if [ ! -f /etc/kuma-agent.conf ]; then
  umask 077
  . /etc/disk-guard.conf
  cat > /etc/kuma-agent.conf <<C
# kuma-agent: secret shared with Uptime Kuma (X-Kuma-Secret header) and the Telegram bot (taken from disk-guard)
SECRET=$(openssl rand -hex 24)
TG_TOKEN=$TG_TOKEN
TG_CHAT=$TG_CHAT
BIND=172.17.0.1
PORT=8790
# monitor host -> what may be auto-fixed. Hosts not listed here: diagnosed from outside only, nothing is fixed.
HINTS={"www.example.com": ["my-web-container", "cloudflared.service"], "status.example.com": ["@a1-health", "health-web"]}
# monitor host that runs ELSEWHERE -> Tailscale peers at that site, to tell "whole site offline" from "service broken" (read-only)
REMOTE={"home.example.com": ["home-server", "home-nas"]}
# Optional: a small local model (see ../ollama) used only when Claude cannot be reached
#LOCAL_URL=http://127.0.0.1:11434
#LOCAL_MODEL=gemma3:4b
# Optional: command that gets every message sent to Telegram on stdin, so the chat bot knows about it (see ../telegram-context)
#TG_LOG_CMD=docker exec -i -u agent -e HOME=/home/agent rdesktop /home/agent/bin/tg-sent uptime-kuma
C
fi
mkdir -p /var/lib/kuma-agent; chmod 700 /var/lib/kuma-agent; touch /var/log/kuma-agent.log; chmod 600 /var/log/kuma-agent.log
docker exec -u agent rdesktop mkdir -p /home/agent/kuma-agent/no-telegram
systemctl daemon-reload; systemctl enable -q kuma-agent; systemctl restart kuma-agent
sleep 2; systemctl is-active kuma-agent
