#!/bin/bash
# Backup schedule for the a1-main boot volume: Sunday + Wednesday 18:00 UTC (3-4 days apart; OCI has no 3-day period),
# keeps at most 4 backups (each lives 13 days) so that, with 1 manual backup, the total stays ≤ 5 free backups (20 Dec 2026).
# Re-run this script after rebuilding the machine: it finds the running machine's boot volume and attaches the schedule to it.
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
echo "assigned to boot volume:"; oci bv volume-backup-policy-assignment get-volume-backup-policy-asset-assignment --asset-id "$BV" --query 'data[].{policy:"policy-id",asset:"asset-id"}' | grep -c "$PID"
