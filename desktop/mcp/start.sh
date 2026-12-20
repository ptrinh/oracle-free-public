#!/bin/bash
# Called every minute by the agent user's cron: starts the MCP servers if not running (flock keeps one instance of each).
# Optional: macOS VM screen (VNC to the Proxmox host). Needs no desktop session, so it starts before the check below.
[ -f "$HOME/mcp/mac-desk-mcp.py" ] && (cd "$HOME/mcp" && (flock -n 9 || exit 0; exec python3 mac-desk-mcp.py >> mac-desk-mcp.log 2>&1) 9> /tmp/mac-desk-mcp.lock &)
# Optional: Windows 11 over RDP (Xvfb :50 + xfreerdp3, started by the server itself when needed). Needs no desktop session.
[ -f "$HOME/mcp/win-desk-mcp.py" ] && (cd "$HOME/mcp" && (flock -n 9 || exit 0; exec python3 win-desk-mcp.py >> win-desk-mcp.log 2>&1) 9> /tmp/win-desk-mcp.lock &)
pgrep -u "$(id -u)" -x xfce4-panel >/dev/null || exit 0      # wait until the agent's desktop session exists
cd "$HOME/mcp" || exit 0
(flock -n 9 || exit 0; exec python3 desk-mcp.py >> desk-mcp.log 2>&1) 9> /tmp/desk-mcp.lock &
(flock -n 9 || exit 0; exec playwright-mcp-desk --port 8931 --host 0.0.0.0 --allowed-hosts '*' >> browser-mcp.log 2>&1) 9> /tmp/browser-mcp.lock &
