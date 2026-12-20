#!/bin/bash
set -e
mkdir -p /etc/desktop
[ -s /etc/desktop/shadow-hash ] && usermod -p "$(cat /etc/desktop/shadow-hash)" user
[ -s /etc/desktop/cert.pem ] || openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=a1-desktop" \
    -keyout /etc/desktop/key.pem -out /etc/desktop/cert.pem 2>/dev/null
[ -s /etc/xrdp/rsakeys.ini ] || xrdp-keygen xrdp /etc/xrdp/rsakeys.ini >/dev/null
chgrp xrdp /etc/desktop/key.pem /etc/desktop/cert.pem /etc/xrdp/rsakeys.ini; chmod 640 /etc/desktop/key.pem /etc/xrdp/rsakeys.ini; chmod 644 /etc/desktop/cert.pem
chown user:user /home/user
[ -e /home/user/.bashrc ] || cp -rT /etc/skel /home/user && chown -R user:user /home/user/.[!.]* 2>/dev/null || true
# agent user (Claude Code): own password + home
[ -s /etc/desktop/shadow-hash-agent ] && usermod -p "$(cat /etc/desktop/shadow-hash-agent)" agent
chown agent:agent /home/agent; chmod 700 /home/agent
[ -e /home/agent/.bashrc ] || { cp -rT /etc/skel /home/agent; chown -R agent:agent /home/agent/.[!.]* 2>/dev/null || true; }
ln -snf "/usr/share/zoneinfo/${TZ:-UTC}" /etc/localtime
mkdir -p /run/dbus /var/run/xrdp; rm -f /run/dbus/pid /var/run/xrdp/*.pid /var/run/xrdp-sesman.pid /tmp/.X*-lock
dbus-daemon --system --fork
# cron: user crontabs live in the ./var/cron volume, so they survive container recreation
chown root:crontab /var/spool/cron/crontabs; chmod 1730 /var/spool/cron/crontabs
rm -f /var/run/crond.pid; cron
# Cloudflare WARP: background service (no systemd); the device registration lives in the ./var/warp volume
if [ -x /usr/bin/warp-svc ] && [ -e /dev/net/tun ]; then (warp-svc >/var/log/warp-svc.log 2>&1 &); fi
xrdp-sesman
# The agent's desktop is always available without anyone opening RDP: a session is created when the container starts
# (logging in over RDP as user agent afterwards attaches to this same session).
(sleep 4; su - agent -c 'xrdp-sesrun -g 1600x900 -b 24' >/var/log/agent-session.log 2>&1) &
exec xrdp --nodaemon
