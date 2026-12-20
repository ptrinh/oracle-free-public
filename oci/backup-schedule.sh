#!/bin/bash
# Lịch backup ổ boot a1-main: Chủ nhật + thứ Tư 18:00 UTC (cách nhau 3-4 ngày; OCI không có chu kỳ 3 ngày),
# giữ tối đa 4 bản (mỗi bản sống 13 ngày) để cùng 1 bản tay vẫn ≤ 5 bản miễn phí (20/12/2026).
# Chạy lại script sau khi dựng lại máy: nó tìm ổ boot của máy đang chạy và gắn lịch vào ổ đó.
set -euo pipefail
cd "$(dirname "$0")"; source ./env.sh
export OCI_CLI_KEY_FILE="${OCI_CLI_KEY_FILE:?path to your API private key}" PYTHONWARNINGS=ignore SUPPRESS_LABEL_WARNING=True
T=$OCI_CLI_TENANCY; AD=${A1_AD:?set A1_AD in env.sh}
ID=$(oci compute instance list -c $T --display-name "$A1_NAME" --lifecycle-state RUNNING --query 'data[0].id' --raw-output)
BV=$(oci compute boot-volume-attachment list -c $T --availability-domain $AD --instance-id $ID --query 'data[0]."boot-volume-id"' --raw-output)
SCHED='[{"backupType":"INCREMENTAL","period":"ONE_WEEK","offsetType":"STRUCTURED","dayOfWeek":"SUNDAY","hourOfDay":18,"timeZone":"UTC","retentionSeconds":1123200},{"backupType":"INCREMENTAL","period":"ONE_WEEK","offsetType":"STRUCTURED","dayOfWeek":"WEDNESDAY","hourOfDay":18,"timeZone":"UTC","retentionSeconds":1123200}]'
PID=$(oci bv volume-backup-policy list -c $T --query 'data[?"display-name"==`a1-weekly-keep4`]|[0].id' --raw-output 2>/dev/null || true)
if [ -z "$PID" ] || [ "$PID" = null ]; then
  PID=$(oci bv volume-backup-policy create -c $T --display-name a1-weekly-keep4 --schedules "$SCHED" --query 'data.id' --raw-output)
else
  oci bv volume-backup-policy update --policy-id "$PID" --schedules "$SCHED" --force >/dev/null
fi
CUR=$(oci bv volume-backup-policy-assignment get-volume-backup-policy-asset-assignment --asset-id "$BV" --query 'data[0]."policy-id"' --raw-output 2>/dev/null || true)
[ "$CUR" = "$PID" ] || oci bv volume-backup-policy-assignment create --asset-id "$BV" --policy-id "$PID" >/dev/null
oci bv volume-backup-policy get --policy-id "$PID" --query 'data.{name:"display-name",schedules:schedules}'
echo "gán cho ổ boot:"; oci bv volume-backup-policy-assignment get-volume-backup-policy-asset-assignment --asset-id "$BV" --query 'data[].{policy:"policy-id",asset:"asset-id"}' | grep -c "$PID"
