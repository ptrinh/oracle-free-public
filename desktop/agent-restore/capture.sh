#!/bin/bash
# Run on the A1 host (as a user with sudo), in ~/desktop: captures a baseline of the agent user's desktop
# and puts it into the container at /opt/agent-baseline (owned by root, read-only for agent). Re-run whenever you want to change the baseline,
# and after recreating the rdesktop container (/opt inside the container is lost on recreation).
set -euo pipefail
cd ~/desktop
B=agent-baseline
sudo mkdir -p $B/home
sudo rsync -a --delete --delete-excluded \
  --exclude=/mcp --exclude=/agent-check \
  --exclude=/.claude --exclude=/.claude.json --exclude=/.bun --exclude=/.npm --exclude=/.cache/claude-cli-nodejs \
  --exclude=/.gnupg --exclude=/.ssh --exclude=/.gitconfig --exclude=/.config/gh --exclude=/bin \
  --exclude=/.cache/ms-playwright-mcp --exclude=/.Xauthority --exclude=/.ICEauthority --exclude=/.dbus \
  --exclude=/thinclient_drives --exclude='/.xorgxrdp.*' --exclude=/.cache/sessions \
  --exclude="${EXTRA_EXCLUDE:-/wt-test}" --exclude='._*' \
  home-agent/ $B/home/
docker exec -u agent rdesktop crontab -l | sudo tee $B/crontab >/dev/null
sudo cp agent-restore/restore.py $B/restore.py
docker exec rdesktop rm -rf /opt/agent-baseline
sudo docker cp $B rdesktop:/opt/agent-baseline
docker exec rdesktop sh -c 'chown -R root:root /opt/agent-baseline && chmod -R a+rX,go-w /opt/agent-baseline && chmod 755 /opt/agent-baseline/restore.py'
echo "baseline: $(sudo du -sh $B/home | cut -f1), $(sudo find $B/home | wc -l) entries; crontab $(sudo wc -l < $B/crontab) lines"
