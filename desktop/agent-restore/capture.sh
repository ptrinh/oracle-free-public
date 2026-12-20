#!/bin/bash
# Chạy trên máy chủ A1 (user có sudo), trong ~/desktop: chụp bản gốc cho desktop của user agent
# rồi đưa vào container ở /opt/agent-baseline (root sở hữu, agent chỉ đọc). Chạy lại mỗi khi muốn đổi bản gốc,
# và sau khi tạo lại container rdesktop (thư mục /opt trong container mất khi tạo lại).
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
echo "bản gốc: $(sudo du -sh $B/home | cut -f1), $(sudo find $B/home | wc -l) mục; crontab $(sudo wc -l < $B/crontab) dòng"
