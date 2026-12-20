#!/bin/bash
# Cron của user agent gọi mỗi phút: bật hai máy chủ MCP nếu chưa chạy (flock giữ mỗi cái một bản).
pgrep -u "$(id -u)" -x xfce4-panel >/dev/null || exit 0      # chờ phiên desktop của agent có sẵn
cd "$HOME/mcp" || exit 0
(flock -n 9 || exit 0; exec python3 desk-mcp.py >> desk-mcp.log 2>&1) 9> /tmp/desk-mcp.lock &
(flock -n 9 || exit 0; exec playwright-mcp-desk --port 8931 --host 0.0.0.0 --allowed-hosts '*' >> browser-mcp.log 2>&1) 9> /tmp/browser-mcp.lock &
