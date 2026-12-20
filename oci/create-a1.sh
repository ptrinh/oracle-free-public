#!/bin/bash
# Thử tạo máy VM.Standard.A1.Flex, lặp 2 phút/lần qua từng AD tới khi được.
# Chạy: OCI_CLI_KEY_FILE=~/.oci/key.pem ./create-a1.sh
set -uo pipefail
cd "$(dirname "$0")"
source ./${OCI_ENV:-env.sh}
export OCI_CLI_KEY_FILE="${OCI_CLI_KEY_FILE:?path to your API private key}"
export SUPPRESS_LABEL_WARNING=True PYTHONWARNINGS=ignore
C="$OCI_CLI_TENANCY"
LOG=${CREATE_LOG:-./create-a1.log}
say() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }
q() { local out; out=$(oci "$@" --raw-output 2>>"$LOG") || return 1; [ "$out" = "null" ] && out=""; echo "$out"; }

# --- Mạng: dùng lại nếu đã có ---
VCN=$(q network vcn list -c "$C" --display-name free-vcn --query 'data[0].id')
if [ -z "$VCN" ]; then
  say "Tạo VCN free-vcn"
  VCN=$(q network vcn create -c "$C" --display-name free-vcn --cidr-block 10.0.0.0/16 --dns-label freevcn \
        --wait-for-state AVAILABLE --query 'data.id') || { say "Tạo VCN lỗi"; exit 1; }
  IGW=$(q network internet-gateway create -c "$C" --vcn-id "$VCN" --is-enabled true --display-name free-igw \
        --wait-for-state AVAILABLE --query 'data.id')
  RT=$(q network vcn get --vcn-id "$VCN" --query 'data."default-route-table-id"')
  oci network route-table update --rt-id "$RT" --force \
    --route-rules "[{\"destination\":\"0.0.0.0/0\",\"destinationType\":\"CIDR_BLOCK\",\"networkEntityId\":\"$IGW\"}]" >>"$LOG" 2>&1
fi
SUBNET=$(q network subnet list -c "$C" --vcn-id "$VCN" --display-name free-subnet --query 'data[0].id')
if [ -z "$SUBNET" ]; then
  say "Tạo subnet free-subnet"
  SUBNET=$(q network subnet create -c "$C" --vcn-id "$VCN" --display-name free-subnet --cidr-block 10.0.0.0/24 \
           --dns-label freesub --wait-for-state AVAILABLE --query 'data.id') || { say "Tạo subnet lỗi"; exit 1; }
fi

# --- Image Ubuntu bản đầy đủ cho ARM ---
IMAGE=$(q compute image list -c "$C" --operating-system "Canonical Ubuntu" --operating-system-version "24.04" \
        --shape VM.Standard.A1.Flex --sort-by TIMECREATED --sort-order DESC --query 'data[0].id')
[ -n "$IMAGE" ] || { say "Không tìm thấy image Ubuntu 24.04 aarch64"; exit 1; }

ADS=$(q iam availability-domain list -c "$C" --query 'join(`\n`, data[].name)')
[ -n "$ADS" ] || { say "Không lấy được danh sách AD"; exit 1; }
say "VCN=$VCN SUBNET=$SUBNET IMAGE=$IMAGE"; say "AD: $(echo $ADS)"

EXIST=$(q compute instance list -c "$C" --display-name "$A1_NAME" \
        --query 'data[?"lifecycle-state"!=`TERMINATED`&&"lifecycle-state"!=`TERMINATING`]|[0].id')
[ -z "$EXIST" ] || { say "Đã có máy $A1_NAME: $EXIST — không tạo thêm."; exit 0; }

n=0
while :; do
  for AD in $ADS; do
    n=$((n+1))
    OUT=$(oci compute instance launch --no-retry -c "$C" --availability-domain "$AD" \
            --shape VM.Standard.A1.Flex --shape-config "{\"ocpus\":$A1_OCPUS,\"memoryInGBs\":$A1_MEM_GB}" \
            --image-id "$IMAGE" --subnet-id "$SUBNET" --assign-public-ip true \
            --boot-volume-size-in-gbs "$A1_BOOT_GB" --display-name "$A1_NAME" \
            --ssh-authorized-keys-file "$SSH_PUBKEY" 2>&1)
    if [ $? -eq 0 ]; then
      ID=$(echo "$OUT" | grep -oE 'ocid1\.instance\.[a-z0-9.-]+' | head -1)
      say "ĐƯỢC MÁY ở $AD sau $n lần: $ID"
      sleep 60
      IP=$(q compute instance list-vnics --instance-id "$ID" --query 'data[0]."public-ip"')
      say "IP công khai: $IP  →  ssh ubuntu@$IP"
      osascript -e "display notification \"ssh ubuntu@$IP\" with title \"Oracle A1 đã tạo xong\"" 2>/dev/null
      exit 0
    fi
    MSG=$(echo "$OUT" | grep -m1 '"message"' || echo "$OUT" | tail -1)
    say "#$n $AD: $MSG"
    # Lỗi không phải hết máy / quá tải thì dừng, đừng lặp vô ích
    # Quota mới sửa cần vài phút mới có hiệu lực: cho phép lỗi quota tối đa 5 lần
    if echo "$OUT" | grep -q QuotaExceeded && [ "${qe:=0}" -lt 5 ]; then qe=$((qe+1)); sleep 120; continue; fi
    echo "$OUT" | grep -Eqi 'capacity|TooManyRequests|InternalError|timed out|timeout' || { say "Lỗi khác hết-máy, dừng."; echo "$OUT" >>"$LOG"; exit 1; }
    sleep 120
  done
done
