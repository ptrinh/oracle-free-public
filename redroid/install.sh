#!/bin/bash
# Chạy trên A1 (host). Nạp binder, cài adb, bật redroid, mở ADB cho tailnet.
set -euo pipefail
cd "$(dirname "$0")"
echo 'binder_linux' | sudo tee /etc/modules-load.d/redroid.conf >/dev/null
echo 'options binder_linux devices="binder,hwbinder,vndbinder"' | sudo tee /etc/modprobe.d/redroid.conf >/dev/null
lsmod | grep -q '^binder_linux' || sudo modprobe binder_linux
command -v adb >/dev/null || sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q adb
docker compose up -d
# NO_SERVE=1: chỉ dùng nội bộ máy (CI trên a1-us), không mở ADB cho tailnet
[ -n "${NO_SERVE:-}" ] || sudo tailscale serve --bg --tcp 5555 tcp://127.0.0.1:5555
