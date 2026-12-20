#!/bin/bash
# Run on A1 (host). Loads binder, installs adb, starts redroid, exposes ADB to the tailnet.
set -euo pipefail
cd "$(dirname "$0")"
echo 'binder_linux' | sudo tee /etc/modules-load.d/redroid.conf >/dev/null
echo 'options binder_linux devices="binder,hwbinder,vndbinder"' | sudo tee /etc/modprobe.d/redroid.conf >/dev/null
lsmod | grep -q '^binder_linux' || sudo modprobe binder_linux
command -v adb >/dev/null || sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q adb
docker compose up -d
# NO_SERVE=1: local use only (CI on a1-us), do not expose ADB to the tailnet
[ -n "${NO_SERVE:-}" ] || sudo tailscale serve --bg --tcp 5555 tcp://127.0.0.1:5555
