#!/bin/bash
# Thử tạo máy a1-main-new (4 OCPU / 24 GB, Ubuntu 24.04 sạch, ổ 150 GB), mỗi GAP giây.
# (Bản sao ổ 200 GB bị Oracle chặn vì giới hạn dung lượng; ổ 150 GB thì được — thử 12/12/2026.)
# Dừng khi: được máy; hoặc a1-main đã tự lên 4/24 (quota chặn máy mới); hoặc lỗi lạ.
# Chạy: GAP=45 OCI_CLI_KEY_FILE=~/.oci/key.pem ./launch-new.sh
cd "$(dirname "$0")"; source ./env.sh
export OCI_CLI_KEY_FILE="${OCI_CLI_KEY_FILE:?path to your API private key}" PYTHONWARNINGS=ignore SUPPRESS_LABEL_WARNING=True
T=$OCI_CLI_TENANCY; GAP=${GAP:-45}; NEW=a1-main-new
say(){ echo "$(date '+%F %T') $*"; }
OLD=$(oci compute instance list -c $T --display-name "$A1_NAME" --lifecycle-state RUNNING --query 'data[0].id' --raw-output)
AD=$(oci compute instance get --instance-id $OLD --query 'data."availability-domain"' --raw-output)
SUBNET=$(oci compute instance list-vnics --instance-id $OLD --query 'data[0]."subnet-id"' --raw-output)
IMAGE=$(oci compute image list -c $T --operating-system "Canonical Ubuntu" --operating-system-version "24.04" \
        --shape VM.Standard.A1.Flex --sort-by TIMECREATED --sort-order DESC --query 'data[0].id' --raw-output)
[ -n "$IMAGE" ] && [ "$IMAGE" != null ] || { say "không tìm thấy image Ubuntu 24.04 aarch64"; exit 1; }
existing(){ oci compute instance list -c $T --display-name $NEW --query 'data[?"lifecycle-state"!=`TERMINATED` && "lifecycle-state"!=`TERMINATING`]|[0].id' --raw-output 2>/dev/null; }
ocpu_old(){ oci compute instance get --instance-id $OLD --query 'data."shape-config".ocpus' --raw-output 2>/dev/null | cut -d. -f1; }
n=0; qe=0; say "bắt đầu, thử mỗi ${GAP}s"
while :; do
  n=$((n+1))
  E=$(existing); [ -n "$E" ] && [ "$E" != null ] && break
  OUT=$(oci compute instance launch --no-retry -c $T --availability-domain "$AD" --shape VM.Standard.A1.Flex \
        --shape-config '{"ocpus":4,"memoryInGBs":24}' --image-id "$IMAGE" --boot-volume-size-in-gbs ${NEW_DISK_GB:-150} --subnet-id "$SUBNET" \
        --ssh-authorized-keys-file "$SSH_PUBKEY" \
        --assign-public-ip true --display-name $NEW 2>&1) && break
  MSG=$(echo "$OUT" | grep -m1 '"message"' | cut -c1-160); [ -n "$MSG" ] || MSG=$(echo "$OUT" | tail -1 | cut -c1-160)
  [ $((n % 20)) = 1 ] && say "lần $n: $MSG"
  if echo "$OUT" | grep -Eqi 'QuotaExceeded|LimitExceeded|quota'; then
    [ "$(ocpu_old)" -ge 4 ] 2>/dev/null && { say "a1-main đã lên 4 OCPU tại chỗ — không cần máy mới, dừng"; exit 3; }
    : # quota bị giữ tạm khi vòng nâng tại chỗ đang chạy cùng lúc — thử lại
  elif ! echo "$OUT" | grep -Eqi 'capacity|TooManyRequests|InternalError|timed out|timeout|clock skew'; then
    say "lỗi lạ ở lần $n: $MSG — dừng"; exit 1
  fi
  echo "$OUT" | grep -qi TooManyRequests && sleep 120
  sleep $GAP
done
say "ĐƯỢC MÁY $NEW ở lần $n — chờ RUNNING"
sleep 20; E=$(existing)
oci compute instance get --instance-id "$E" --query 'data."lifecycle-state"' --raw-output
for i in $(seq 1 20); do
  S=$(oci compute instance get --instance-id "$E" --query 'data."lifecycle-state"' --raw-output); [ "$S" = RUNNING ] && break; sleep 15
done
IP=$(oci compute instance list-vnics --instance-id "$E" --query 'data[0]."public-ip"' --raw-output)
say "trạng thái $S, IP tạm $IP"
osascript -e "display notification \"a1-main-new 4/24 đã tạo, IP tạm $IP\" with title \"Oracle A1\"" 2>/dev/null
exit 0
