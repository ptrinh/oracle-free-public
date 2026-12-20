#!/bin/bash
# Mount bucket Object Storage (Always Free 20 GB) tại /storage/oracle1 trên máy A1.
# Xác thực bằng instance principal: không có khoá nào trên máy (dynamic group + policy tạo bằng ../oci/objstore.sh).
# Chạy trên máy A1 bằng user có sudo:
#   OS_NAMESPACE=$(oci os ns get …) OS_COMPARTMENT=<OCID> OS_REGION=ap-singapore-2 OS_BUCKET=a1-storage bash setup.sh
set -euo pipefail
: "${OS_NAMESPACE:?set OS_NAMESPACE (oci os ns get)}" "${OS_COMPARTMENT:?set OS_COMPARTMENT (tenancy or compartment OCID)}" "${OS_REGION:?set OS_REGION}"
OS_BUCKET=${OS_BUCKET:-a1-storage}
# rclone của apt (1.60) chưa có backend oracleobjectstorage, và bản đó đang dùng cho backup restic,
# nên cài một bản rclone chính thức riêng ở /opt/rclone-oracle1, không đụng /usr/bin/rclone.
if [ ! -x /opt/rclone-oracle1/rclone ]; then
  T=$(mktemp -d); cd "$T"
  curl -fsSLO https://downloads.rclone.org/rclone-current-linux-arm64.zip
  V=$(curl -fsSL https://downloads.rclone.org/version.txt | awk '{print $2}')
  curl -fsSL "https://downloads.rclone.org/$V/SHA256SUMS" \
    | awk -v f="rclone-$V-linux-arm64.zip" '$2==f {print $1"  rclone-current-linux-arm64.zip"}' | sha256sum -c -
  unzip -q rclone-current-linux-arm64.zip
  sudo install -D -m 755 rclone-*-linux-arm64/rclone /opt/rclone-oracle1/rclone
  cd /; rm -rf "$T"
fi
sudo mkdir -p /etc/rclone /storage/oracle1 /var/cache/rclone-oracle1
sudo tee /etc/rclone/oracle1.conf >/dev/null <<C
[oracle1]
type = oracleobjectstorage
provider = instance_principal_auth
namespace = $OS_NAMESPACE
compartment = $OS_COMPARTMENT
region = $OS_REGION
C
sudo tee /etc/systemd/system/storage-oracle1.service >/dev/null <<U
[Unit]
Description=rclone mount: Oracle Object Storage $OS_BUCKET -> /storage/oracle1
After=network-online.target
Wants=network-online.target

[Service]
Type=notify
ExecStart=/opt/rclone-oracle1/rclone mount oracle1:$OS_BUCKET /storage/oracle1 \
  --config /etc/rclone/oracle1.conf --allow-other --uid 1000 --gid 1000 --umask 077 --default-permissions \
  --vfs-cache-mode writes --vfs-cache-max-size 2G --vfs-cache-max-age 24h \
  --cache-dir /var/cache/rclone-oracle1 --dir-cache-time 5m --log-level NOTICE
ExecStop=/usr/bin/fusermount3 -u /storage/oracle1
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
U
sudo systemctl daemon-reload
sudo systemctl enable --now storage-oracle1.service
